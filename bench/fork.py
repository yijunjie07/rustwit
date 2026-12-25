#!/usr/bin/env python3
"""分叉台：同一局打到同一秒，换运气重打，看那一刻到底谁占优。用来找“神来之笔”：只看家底的裁判说她要输，重打却多半会赢，
就是裁判看不见的优势（看起来要输，其实已经赢了）；重打也多半输，那次翻盘就只是运气。
用法：RW_BUILD=当时的程序/build bench/fork.py 目录 --map 地图目录 --first 那批局的种子 --teach 地图目录,… [--take 40 --times 8] [--cloud inf]
每局都存，断了用同一条命令接着打"""

import argparse, json, os, sys, threading, time

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np

import atlas, cloud, factory, foster, general


def moments(d):
    """一批局里中途记下的处境：(第几局, 哪一方, 第几秒, 双方家底, 这一方最后赢没赢)"""
    for q in factory.rows(d + '/对局.jsonl'):
        for t in (0, 1):
            for c, s in zip((q.get('cuts') or [[], []])[t], (q.get('scene') or [[], []])[t]):
                if s and q['win'] in (0, 1):
                    yield q, t, c, np.r_[s[0], s[1], c / 300], q['win'] if t == 0 else 1 - q['win']


class Judge:
    """只看双方家底（各 30 项）和时间的裁判：一层随机特征加逻辑回归，够准也不会背题"""

    def __init__(s, X, y, lam=3.0):
        s.mu, s.sd = X.mean(0), X.std(0) + 1e-6
        r = np.random.default_rng(1)
        s.A, s.b = r.normal(size=(X.shape[1], 300)) * 0.12, r.uniform(0, 6.283, 300)
        F, s.w = s.f(X), np.zeros(X.shape[1] + 301)
        for _ in range(12):
            p = 1 / (1 + np.exp(-F @ s.w))
            H = (F * (p * (1 - p) + 1e-4)[:, None]).T @ F + lam * np.eye(len(s.w))
            s.w += np.linalg.solve(H, F.T @ (y - p) - lam * s.w)

    def f(s, X):
        Z = (np.atleast_2d(X) - s.mu) / s.sd
        return np.c_[Z, np.cos(Z @ s.A + s.b), np.ones(len(Z))]

    def __call__(s, X):
        return 1 / (1 + np.exp(-s.f(X) @ s.w))


def main():
    p = argparse.ArgumentParser()
    p.add_argument('out')
    p.add_argument('--map', required=True)
    p.add_argument('--first', type=int, required=True)
    p.add_argument('--teach', required=True)
    p.add_argument('--take', type=int, default=40)
    p.add_argument('--times', type=int, default=8)
    p.add_argument('--low', type=float, default=0.2)
    p.add_argument('--jobs', type=int, default=4)
    p.add_argument('--cloud', type=float, default=0)
    a = p.parse_args()
    os.makedirs(a.out, exist_ok=True)
    hold, t0, note = atlas.lock(a.out), time.time(), open(a.out + '/结果.txt', 'a')
    say = lambda x: (print(x, flush=True), print(x, file=note, flush=True))
    D = [(d, *m) for d in dict.fromkeys([*a.teach.split(','), a.map]) for m in moments(d)]
    X, y = np.array([m[4] for m in D]), np.array([m[5] for m in D], float)
    who = np.array([hash((m[0], m[1]['k'])) % 5 for m in D])  # 同一局的不同时刻分在一起，裁判没见过它要评的局
    P = np.zeros(len(D))
    for j in range(5):
        P[who == j] = Judge(X[who != j], y[who != j])(X[who == j])
    say(
        f'裁判看过 {len(D)} 个时刻；它说 0–20% 的，真赢 {100 * y[P < 0.2].mean():.0f}%；说 40–60% 的 {100 * y[(P > 0.4) & (P < 0.6)].mean():.0f}%；说 80% 以上的 {100 * y[P > 0.8].mean():.0f}%'
    )
    C = [(P[i], m) for i, m in enumerate(D) if m[0] == a.map and 150 <= m[3] <= 480 and P[i] < a.low and m[5] == 1]
    r = np.random.default_rng(4)
    C = [C[i] for i in r.permutation(len(C))[: a.take]]
    M, box, mu = atlas.Map(a.map), a.out + '/对局.jsonl', threading.Lock()
    done = {tuple(q['key']) for q in factory.rows(box)}

    def one(j):
        n, luck = j
        q, c = C[n][1][1], C[n][1][3]
        k = atlas.job(M, q['map'], a.first + q['k'], [[np.array(z) for z in p] for p in q['z']], q['cuts'])
        g = foster.play((*k[:5], k[5] + ([f'-Drwbrain.reseed={c * 60}:{luck}'] if luck else [])))
        if not g['error']:
            with mu, open(box, 'a') as f:
                f.write(
                    json.dumps(dict(key=[q['k'], C[n][1][2], c, luck], win={'win': 1.0, 'loss': 0.0}.get(g['result'], 0.5)))
                    + '\n'
                )

    if a.cloud:
        cloud.SKIP += ['*.buys', '*.fields', '*.grounds', '*.done.csv', '*deeds.csv']
        cloud.start(a.cloud)
    J = [
        (n, luck)
        for luck in range(a.times + 1)
        for n in range(len(C))
        if (C[n][1][1]['k'], C[n][1][2], C[n][1][3], luck) not in done
    ]
    general.many(J, a.jobs, one)
    T = {tuple(q['key']): q['win'] for q in factory.rows(box)}
    bad, L = 0, []
    for v, (_, q, t, c, *_) in C:
        side = lambda w: w if t == 0 else 1 - w
        first = T.get((q['k'], t, c, 0))
        bad += first is not None and side(first) != 1
        w = [side(T[q['k'], t, c, n]) for n in range(1, a.times + 1) if (q['k'], t, c, n) in T]
        if len(w) >= a.times - 1:
            L.append((sum(x == 1 for x in w), v, q['map'][4:18], t, c, q['k'], len(w)))
    n = np.array([x[0] for x in L])
    say(f'挑了 {len(C)} 局“裁判给不到 {100 * a.low:.0f}%、她却赢了”；原样重打对不上的 {bad} 局')
    say(
        f'换 {a.times} 次运气重打，赢几次：'
        + '，'.join(f'{k} 次的 {(n == k).sum()} 局' for k in range(a.times + 1))
        + f'；平均赢 {100 * n.mean() / a.times:.0f}%（裁判平均给 {100 * np.mean([x[1] for x in L]):.0f}%）'
    )
    for x in sorted(L, reverse=True)[:12]:
        say(f'  重打赢 {x[0]}/{x[6]}，裁判给 {100 * x[1]:.0f}%：{x[2]} 座 {x[3]} 第 {x[4] // 60}:{x[4] % 60:02d}（第 {x[5]} 局）')
    print(f'{time.time() - t0:.0f} 秒', flush=True)
    del hold


if __name__ == '__main__':
    main()
