#!/usr/bin/env python3
"""让指挥官自己学战略：随机试 → 裁判打分 → 学出“什么局势选什么” → 用新的继续打。
用法：.venv/bin/python bench/learn.py --out 目录 [--games 700,500,500] [--first 1001] [--jobs 7] [--eval 4]
裁判（critic）看双方真实情况，只在训练里用；指挥官（actor）只看自己侦察到的。"""

import argparse, os, pickle, random, shutil, sys, tempfile, time
from concurrent.futures import ThreadPoolExecutor
import numpy as np

P = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ap = argparse.ArgumentParser()
ap.add_argument('--out', required=True)
ap.add_argument('--games', default='700,500,500')
ap.add_argument('--first', type=int, default=1001)
ap.add_argument('--jobs', type=int, default=7)
ap.add_argument('--eval', type=int, default=4, help='考试用几个新种子')
ap.add_argument('--explore', type=float, default=0.35)
ap.add_argument('--mix', default='.3,.15,.45,.1', help='陪练比例：自己,默认打法,原版 1.8 倍,旧版自己')
ap.add_argument('--maps', default='Beach,Big Is,Dire,Fire,Hills,Ice,Lake,Two')
A = ap.parse_args()
os.makedirs(A.out, exist_ok=True)
OUT = os.path.abspath(A.out)
frozen = tempfile.mkdtemp(prefix='rwl-build-', dir='/tmp')
shutil.copy(P + '/build/rw-brain-agent.jar', frozen)
shutil.copytree(P + '/build/arena', frozen + '/arena')
os.environ['RW_BUILD'] = frozen
sys.path.insert(0, P + '/bench')
sys.dont_write_bytecode = True
import arena

K, OWN, NX = 35, 13, 28
H = 2 + K  # 每行：秒, 是否刚换战略, K 个旋钮, NX 个局势
names = [
    m
    for m in sorted(os.listdir(arena.MAPS))
    if m.startswith('[p2]') and m.endswith('.tmx') and any(q in m for q in A.maps.split(','))
]
R = random.Random(5)
rng = np.random.default_rng(5)
LOG = open(OUT + '/过程.txt', 'a')


def say(*a):
    t = ' '.join(map(str, a))
    print(t, flush=True)
    LOG.write(t + '\n')
    LOG.flush()


def game(m, seed, side, minds, explore=0, level=None):
    """minds[side] 是我方。返回胜负和双方记录。"""
    a = argparse.Namespace(
        work=tempfile.mkdtemp(prefix='rwl-', dir='/tmp'), min=30, plan='', versus='' if level is None else None
    )
    minds = [q or 'fixed' for q in minds]  # 原版那边只记账
    a.extra = lambda s: (
        ['-Drwbrain.rows=true', f'-Drwbrain.explore={explore}'] + [f'-Drwbrain.mind.{t}={minds[t]}' for t in (0, 1) if minds[t]]
    )
    g = arena.play((m, seed, side, level or 0, a))
    rows = []
    for t in (0, 1):
        f = f"{g['dir']}/log/team{t}.rows.csv"
        try:
            rows.append(np.atleast_2d(np.loadtxt(f, delimiter=',')))
        except (OSError, ValueError):
            rows.append(np.zeros((0, H + NX)))
    out = open(g['dir'] + '/out.txt', errors='replace').read()
    if 'BRAIN ERROR' in out:
        say('!! 出错', m, seed, out[out.find('BRAIN ERROR') :][:300])
    tale = (
        [open(os.path.join(g['dir'], 'log', x)).read() for x in sorted(os.listdir(g['dir'] + '/log')) if x.endswith('复盘.txt')]
        if os.path.isdir(g['dir'] + '/log')
        else []
    )
    shutil.rmtree(a.work, ignore_errors=True)
    g.pop('dir', None)
    g.pop('stat', None)
    return g, rows, tale


def many(jobs):
    with ThreadPoolExecutor(A.jobs) as ex:
        return list(ex.map(lambda j: game(*j), jobs))


# ---- 小神经网络（numpy）
def fit(X, Y, G, hidden, epochs=40, l2=1e-4, seed=0):
    """二分类，Y 可以是 0..1 的软标签。按局切分验证集，验证误差最小时停。"""
    r = np.random.default_rng(seed)
    gs = np.unique(G)
    val = np.isin(G, r.choice(gs, max(1, len(gs) // 6), replace=False))
    tr = np.where(~val)[0]
    sz = [X.shape[1]] + hidden + [1]
    w = [r.normal(0, 1 / np.sqrt(sz[i]), (sz[i], sz[i + 1])) for i in range(len(sz) - 1)]
    b = [np.zeros(n) for n in sz[1:]]
    w[-1] *= 0.1
    ps = w + b
    m = [np.zeros_like(p) for p in ps]
    v = [np.zeros_like(p) for p in ps]
    k = 0
    best = (9, None)

    def fwd(x):
        a = [x]
        for i in range(len(w)):
            z = a[-1] @ w[i] + b[i]
            a.append(np.tanh(z) if i < len(w) - 1 else z)
        return a

    def loss(i):
        z = np.clip(fwd(X[i])[-1][:, 0], -30, 30)
        return float(np.mean(np.log1p(np.exp(z)) - Y[i] * z))

    for ep in range(epochs):
        r.shuffle(tr)
        for s in range(0, len(tr), 256):
            i = tr[s : s + 256]
            a = fwd(X[i])
            d = (1 / (1 + np.exp(-np.clip(a[-1], -30, 30))) - Y[i][:, None]) / len(i)
            gw, gb = [0] * len(w), [0] * len(w)
            for l in reversed(range(len(w))):
                gw[l] = a[l].T @ d + l2 * w[l]
                gb[l] = d.sum(0)
                d = (d @ w[l].T) * (1 - a[l] ** 2) if l else d
            k += 1
            for p, g, mm, vv in zip(ps, gw + gb, m, v):
                mm *= 0.9
                mm += 0.1 * g
                vv *= 0.999
                vv += 0.001 * g * g
                p -= 0.002 * (mm / (1 - 0.9**k)) / (np.sqrt(vv / (1 - 0.999**k)) + 1e-8)
        L = loss(np.where(val)[0])
        if L < best[0] - 1e-5:
            best = (L, [p.copy() for p in ps], ep)
        elif ep - best[2] > 6:
            break
    n = len(w)
    y = Y[val].mean()
    base = float(-(y * np.log(y + 1e-9) + (1 - y) * np.log(1 - y + 1e-9)))
    return best[1][:n], best[1][n:], best[0], base


def run(net, X):
    a = X
    for i, (w, b) in enumerate(zip(*net[:2])):
        a = a @ w + b
        a = np.tanh(a) if i < len(net[0]) - 1 else a
    return a[:, 0]


def crit(a, b):
    return np.hstack([a[:, H : H + OWN], b[:, H : H + OWN], a[:, [H + 13, H + 22, H + 25, H + 26]]])  # 双方真实家底 + 时间和地图


def learn(data, name):
    CX, CY, CG, S = [], [], [], []
    for n, (g, rows, _) in enumerate(data):
        if g.get('result') is None:
            continue
        T = [{int(r[0]): i for i, r in enumerate(rw)} for rw in rows]
        for t in (0, 1):
            y = 0.5 if g['result'] == 'draw' else float((g['result'] == 'win') == (g['side'] == t))
            o = 1 - t
            ts = [x for x in T[t] if x in T[o]]
            if ts and not (g.get('level') and t != g['side']):
                CX.append(crit(rows[t][[T[t][x] for x in ts]], rows[o][[T[o][x] for x in ts]]))
                CY.append(np.full(len(ts), y))
                CG.append(np.full(len(ts), n))
            for i in np.where(rows[t][:, 1] == 1)[0] if len(rows[t]) and not (g.get('level') and t != g['side']) else []:
                x = int(rows[t][i, 0])
                later = [q for q in ts if x + 150 <= q <= x + 210]
                S.append((n, rows[t][i], (rows[t][T[t][later[-1]]], rows[o][T[o][later[-1]]]) if later else None, y))
    X = np.vstack(CX)
    mu, sd = X.mean(0), X.std(0) + 1e-3
    c = fit((X - mu) / sd, np.concatenate(CY), np.concatenate(CG), [32], seed=1)
    say(f'  裁判：{len(X)} 个时刻，误差 {c[2]:.3f}（瞎猜 {c[3]:.3f}，越小越准）')
    y = np.array([s[3] for s in S])
    has = np.array([s[2] is not None for s in S])
    v = y.copy()
    if has.any():
        z = crit(np.array([s[2][0] for s in S if s[2]]), np.array([s[2][1] for s in S if s[2]]))
        v[has] = 0.85 / (1 + np.exp(-run(c, np.clip((z - mu) / sd, -4, 4)))) + 0.15 * y[has]
    D = np.array([s[1] for s in S])
    G = np.array([s[0] for s in S])
    x = D[:, H:]
    m2, s2 = x.mean(0), x.std(0) + 1e-2
    XX = np.hstack([np.clip((x - m2) / s2, -4, 4), 2 * D[:, 2:H] - 1])
    nets = [fit(XX, v, G, [64, 32], seed=k) for k in range(5)]
    f = f'{OUT}/{name}.mind'
    with open(f, 'w') as o:
        L = lambda q: ' '.join(f'{u:.6g}' for u in q)
        o.write(f'{len(nets)}\n')
        for w, b, *_ in nets:
            o.write(f'{len(w)}\n{L(m2)}\n{L(s2)}\n')
            for wi, bi in zip(w, b):
                o.write(f'{len(wi)}\n' + ''.join(L(q) + '\n' for q in wi) + L(bi) + '\n')
    say(f'  指挥官：{len(S)} 次选择，误差 {np.mean([n[2] for n in nets]):.4f}（不看局势 {np.mean([n[3] for n in nets]):.4f}）')
    return f


def exam(mind, seeds, level=None):
    """新种子、换边、不随机：学出来的 对 固定默认打法（或原版）。"""
    jobs = [
        (
            m,
            s,
            side,
            ([mind, 'fixed'] if side == 0 else ['fixed', mind]) if level is None else ([mind, ''] if side == 0 else ['', mind]),
            0,
            level,
        )
        for s in seeds
        for m in names
        for side in (0, 1)
    ]
    r = many(jobs)
    w = sum(g.get('result') == 'win' for g, _, _ in r)
    l = sum(g.get('result') == 'loss' for g, _, _ in r)
    lo, hi = arena.wilson(w, len(r))
    say(
        f"  考试 对{'默认打法' if level is None else '原版 1.8 倍'}：胜 {w} 负 {l} 平 {len(r) - w - l}，{100 * w / len(r):.0f}%（{100 * lo:.0f}–{100 * hi:.0f}）"
    )
    use = {}  # 它真正用了哪些招，用了的局赢多少
    for g, _, tale in r:
        mine = next((t for t in tale if '战略：' in t), '')
        for x in {q for line in mine.split('\n') if '战略：' in line for q in line.split('战略：')[1].split('（')[0].split('＋')}:
            v = use.setdefault(x, [0, 0])
            v[0] += 1
            v[1] += g.get('result') == 'win'
    say('    用过的招（局数/其中赢）：' + '，'.join(f'{x} {a}/{b}' for x, (a, b) in sorted(use.items(), key=lambda q: -q[1][0])))
    return r


if __name__ == '__main__':
    try:
        data, minds, seed = [], [], A.first
        for n, N in enumerate(map(int, A.games.split(','))):
            t = time.time()
            jobs = []
            save = f'{OUT}/轮{n}.pkl'
            if os.path.exists(save) and os.path.exists(f'{OUT}/mind{n}.mind'):  # 断线后接着练
                data += pickle.load(open(save, 'rb'))
                minds.append(f'{OUT}/mind{n}.mind')
                seed += N // len(names) + 1
                say(f'第 {n} 轮已有，跳过')
                continue
            for k in range(N):
                cur = minds[-1] if minds else 'random'
                kind = R.choices('自默原旧', map(float, A.mix.split(',')))[0]
                foe = {'自': cur, '默': 'fixed', '原': '', '旧': R.choice(minds) if minds else 'random'}[kind]
                side = k // 2 % 2
                jobs.append(
                    (
                        names[k % len(names)],
                        seed + k // len(names),
                        side,
                        [cur, foe] if side == 0 else [foe, cur],
                        A.explore if minds else 1,
                        2 if kind == '原' else None,
                    )
                )
            seed += N // len(names) + 1
            new = many(jobs)
            data += new
            pickle.dump([(g, r, []) for g, r, _ in new], open(save, 'wb'))
            say(
                f"\n第 {n} 轮：{N} 局，{time.time() - t:.0f} 秒；出错 {sum(g['error'] for g, _, _ in new)}，平局 {sum(g.get('result') == 'draw' for g, _, _ in new)}"
            )
            minds.append(learn(data, f'mind{n}'))
            r = exam(minds[-1], range(9000 + 10 * n, 9000 + 10 * n + max(1, A.eval // 2)))
            exam(minds[-1], range(9000 + 10 * n, 9000 + 10 * n + max(1, A.eval // 2)), 2)
            open(f'{OUT}/例子{n}.txt', 'w').write(
                '\n\n'.join(
                    f"{g['map']} 种子{g['seed']} {g.get('result')}\n" + next((q for q in t if '战略：' in q), '')
                    for g, _, t in r[:6]
                )
            )
        say('\n最后一代，换全新种子：')
        exam(minds[-1], range(9500, 9500 + A.eval))
        exam(minds[-1], range(9600, 9600 + A.eval), 2)
    finally:
        shutil.rmtree(frozen, ignore_errors=True)
