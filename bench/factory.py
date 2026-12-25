#!/usr/bin/env python3
"""难题工厂：用几百种开局（任何一张图、任意两个出生点）逼她自己想出不同的赢法。只在 9 张小图上练，早出一大群坦克就够了，学不到别的。
bench/factory.py flip 目录 --lib 开局库 --atlas 地图目录 --book 打法册 --a 名字 --b 名字 --openings 100 --each 4
    换了开局，两种打法的强弱会不会翻？每种开局双方换座位各打 each 局。顺便找出一边倒的、打不完的开局
留出的图（HELD）永远不练，只当考卷。每局都存，断了用同一条命令接着打。要用冻结的程序：RW_BUILD=…/build"""

import argparse, collections, json, os, sys, threading, time

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np

import atlas, cloud, general, panel


def library(lib, held=False):
    """开局库 → [(图, i, j, 我方事实, 对方事实)]；held：只要留出的图，或者只要能练的图"""
    L = json.load(open(lib + '/开局.json'))
    many = sorted(q['map'] for q in L if not q['map'].startswith('[p2]'))
    keep = set(np.random.default_rng(2026).choice(many, 10, replace=False))
    return [(q['map'], *p['spots'], p['me'], p['foe']) for q in L if (q['map'] in keep) == held for p in q['pairs']]


def draw(P, n, seed):
    """先抽图再抽出生点：不然八人图的开局太多，会淹没别的图"""
    r, by = np.random.default_rng(seed), collections.defaultdict(list)
    for p in P:
        by[p[0]].append(p)
    out, names = [], sorted(by)
    while len(out) < n and by:
        for m in r.permutation(names):
            if by[m] and len(out) < n:
                out.append(by[m].pop(int(r.integers(len(by[m])))))
        by = {m: v for m, v in by.items() if v}
        names = sorted(by)
    return out


def rich(stat):
    """打完时双方家底差多少（对数，0 号位减 1 号位）：打不出胜负的局也能看出谁占优"""
    w = [500.0 + sum(c * (b - x) for t, _, c, _, b, x in stat if t == k) for k in (0, 1)]
    return round(float(np.log(max(w[0], 1) / max(w[1], 1))), 2)


def spot(side, i, j):
    """给一方的参数加上“坐哪两个出生点”"""
    return side[0] + [f'-Drwbrain.spots={i},{j}'], side[1]


def seat(M, z, t):
    return panel.seat(t, general.BRAIN, True, M.options(t, [z])), M.genes(z)


def rows(box):
    return [json.loads(l) for l in open(box) if l.endswith('\n')] if os.path.exists(box) else []


def flip(a, M, B):
    box, mu = a.out + '/对局.jsonl', threading.Lock()
    done, P = {tuple(q['key']) for q in rows(box)}, draw(library(a.lib), a.openings, 7)
    J = [(m, i, j, a.first + s, t) for s in range(a.each) for m, i, j, *_ in P for t in (0, 1)]
    J = [k for k in J if k not in done]

    def one(k):
        m, i, j, s, t = k
        g = panel.play((m, s, t, spot(seat(M, B[a.a], t), i, j), seat(M, B[a.b], 1 - t), 0))
        if not g.pop('error'):
            with mu, open(box, 'a') as f:
                f.write(json.dumps(dict(key=k, **g), ensure_ascii=False) + '\n')

    for k in range(0, len(J), 1800):
        general.many(J[k : k + 1800], a.jobs, one)
    R, fact = rows(box), {(m, i, j): me for m, i, j, me, _ in P}
    by = collections.defaultdict(list)
    for q in R:
        by[tuple(q['key'][:3])].append(q)
    ok = {k: v for k, v in by.items() if len(v) >= 2 * a.each - 1 and k in fact}
    say = lambda x: (print(x, flush=True), print(x, file=open(a.out + '/结果.txt', 'a')))
    for name, pick in (
        ('全部', lambda k: True),
        ('陆路通', lambda k: fact[k]['land'] > 0),
        ('陆路不通', lambda k: fact[k]['land'] == 0),
    ):
        V = [np.array([q['score'] for q in v]) for k, v in ok.items() if pick(k)]
        if len(V) < 5:
            continue
        mean, noise = np.array([v.mean() for v in V]), np.mean([v.var(ddof=1) / len(v) for v in V])
        true = max(0, mean.var(ddof=1) - noise) ** 0.5
        n = sum(map(len, V))
        say(
            f'{name}：{len(V)} 种开局 {n} 局，{a.a} 对 {a.b} 得 {100 * mean.mean():.0f}% ±{196 * mean.std() / len(V) ** 0.5:.0f}；'
            f'不同开局之间的真实差别 {100 * true:.0f} 分（运气会有 {100 * noise**0.5:.0f} 分）；打满时间的 {100 * np.mean([q["minutes"] >= 24.9 for k, v in ok.items() if pick(k) for q in v]):.0f}%'
        )


def main():
    p = argparse.ArgumentParser()
    p.add_argument('what', choices=['flip'])
    p.add_argument('out')
    p.add_argument('--lib', required=True)
    p.add_argument('--atlas', required=True)
    p.add_argument('--book', required=True)
    p.add_argument('--a')
    p.add_argument('--b')
    p.add_argument('--openings', type=int, default=100)
    p.add_argument('--each', type=int, default=4)
    p.add_argument('--first', type=int, default=2000000)
    p.add_argument('--jobs', type=int, default=4)
    p.add_argument('--cloud', type=float, default=0)
    a = p.parse_args()
    os.makedirs(a.out, exist_ok=True)
    hold, t0 = atlas.lock(a.out), time.time()
    if a.cloud:
        cloud.SKIP += ['*.buys', '*.fields', '*.grounds', '*.done.csv', '*deeds.csv']
        cloud.start(a.cloud)
    M, q = atlas.Map(a.atlas), np.load(a.book)
    flip(a, M, {k: q[k] for k in q.files})
    print(f'{time.time() - t0:.0f} 秒', flush=True)
    del hold


if __name__ == '__main__':
    main()
