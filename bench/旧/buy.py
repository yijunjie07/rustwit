#!/usr/bin/env python3
"""让大脑自己学运营：乱买 → 看之后局面变好还是变坏 → 学会“什么局势买什么” → 用新的继续打。没有任何手写的先后顺序。
用法：.venv/bin/python bench/buy.py --out 目录 [--games 1500,1200,…] [--jobs 8]   断线后用同一条命令接着练。
裁判（critic）能看双方真实家底，只在训练里用；大脑只看自己侦察到的。"""

import argparse, os, pickle, random, shutil, sys, tempfile, time
from concurrent.futures import ThreadPoolExecutor
import numpy as np

P = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ap = argparse.ArgumentParser()
ap.add_argument('--out', required=True)
ap.add_argument('--games', default='1500,1200,1200,1200,1200')
ap.add_argument('--first', type=int, default=20001)
ap.add_argument('--jobs', type=int, default=8)
ap.add_argument('--eval', type=int, default=2, help='每轮考试用几个新种子')
ap.add_argument('--explore', type=float, default=0.5)
ap.add_argument('--min', type=int, default=25)
ap.add_argument('--keep', type=int, default=3, help='用最近几轮的数据')
ap.add_argument('--mix', default='.5,.15,.35', help='陪练比例：自己和旧版自己,手写规则,原版（各种收入）')
ap.add_argument('--show', default='.5,.2,.1', help='每轮有多少局是看别人打（手写规则对原版），后面的轮次用最后一个数')
ap.add_argument('--maps', default='Beach,Big Is,Dire,Fire,Hills,Ice,Lake,Small,Two')
A = ap.parse_args()
os.makedirs(A.out, exist_ok=True)
OUT = os.path.abspath(A.out)
frozen = tempfile.mkdtemp(prefix='rwb-build-', dir='/tmp')
shutil.copy(P + '/build/rw-brain-agent.jar', frozen)
shutil.copytree(P + '/build/arena', frozen + '/arena')
os.environ['RW_BUILD'] = frozen
sys.path.insert(0, P + '/bench')
sys.dont_write_bytecode = True
import arena

K, OWN, NX = 35, 13, 28
H = 2 + K
NR = H + NX + 2
NB = 1 + NX + 38
names = [
    m
    for m in sorted(os.listdir(arena.MAPS))
    if m.startswith('[p2]') and m.endswith('.tmx') and any(q in m for q in A.maps.split(','))
]
R = random.Random(7)
LOG = open(OUT + '/过程.txt', 'a')


def say(*a):
    t = ' '.join(map(str, a))
    print(t, flush=True)
    LOG.write(t + '\n')
    LOG.flush()


def table(f, n):
    try:
        L = [r for r in (l.split(',') for l in open(f)) if len(r) == n]
        return np.array(L, dtype=np.float32).reshape(-1, n)
    except OSError:
        return np.zeros((0, n), np.float32)


def game(m, seed, side, who, explore, level):
    """who[t]：'' 原版，'rules' 手写规则，'random' 或一份学出来的权重。"""
    a = argparse.Namespace(work=tempfile.mkdtemp(prefix='rwb-', dir='/tmp'), min=A.min, plan='', versus=None if '' in who else '')
    a.extra = lambda s: (
        ['-Drwbrain.rows=true', f'-Drwbrain.explore={explore}']
        + [f'-Drwbrain.mind.{t}=fixed' for t in (0, 1)]
        + [f'-Drwbrain.buy.{t}={who[t]}' for t in (0, 1) if who[t] not in ('', 'rules')]
    )
    g = arena.play((m, seed, side, level, a))
    d = g['dir']
    o = open(d + '/out.txt', errors='replace').read()
    if 'BRAIN ERROR' in o:
        say('!! 出错', m, seed, o[o.find('BRAIN ERROR') :][:300])
    rows = [table(f'{d}/log/team{t}.rows.csv', NR) for t in (0, 1)]
    buys = [table(f'{d}/log/team{t}.buys.csv', NB) for t in (0, 1)]
    tale = (
        [open(os.path.join(d, 'log', x)).read() for x in sorted(os.listdir(d + '/log')) if x.endswith(f'team{side}-复盘.txt')]
        if os.path.isdir(d + '/log')
        else []
    )
    shutil.rmtree(a.work, ignore_errors=True)
    g['who'] = [os.path.basename(w) for w in who]
    g.pop('dir', None)
    g.pop('stat', None)
    return g, rows, buys, (tale or [''])[0]


def many(jobs):
    with ThreadPoolExecutor(A.jobs) as ex:
        return list(ex.map(lambda j: game(*j), jobs))


def fit(X, Y, G, hidden, logistic, epochs=30, seed=0, batch=512, l2=1e-4):
    """按局留出六分之一做验证，验证误差不再下降就停。返回 权重, 偏置, 验证误差, 什么都不看时的误差。"""
    r = np.random.default_rng(seed)
    gs = np.unique(G)
    val = np.isin(G, r.choice(gs, max(1, len(gs) // 6), replace=False))
    tr = np.where(~val)[0]
    va = np.where(val)[0]
    if len(va) > 40000:
        va = r.choice(va, 40000, replace=False)
    sz = [X.shape[1]] + hidden + [1]
    w = [r.normal(0, 1 / np.sqrt(sz[i]), (sz[i], sz[i + 1])).astype(np.float32) for i in range(len(sz) - 1)]
    b = [np.zeros(n, np.float32) for n in sz[1:]]
    w[-1] *= 0.1
    ps = w + b
    m = [np.zeros_like(p) for p in ps]
    v = [np.zeros_like(p) for p in ps]
    k = 0
    best = None
    last = 0

    def fwd(x):
        a = [x]
        for i in range(len(w)):
            z = a[-1] @ w[i] + b[i]
            a.append(np.tanh(z) if i < len(w) - 1 else z)
        return a

    def loss(i):
        z = fwd(X[i])[-1][:, 0]
        if logistic:
            z = np.clip(z, -30, 30)
            return float(np.mean(np.log1p(np.exp(z)) - Y[i] * z))
        return float(np.mean((z - Y[i]) ** 2))

    for ep in range(epochs):
        r.shuffle(tr)
        lr = 0.002 * (1 if ep < 8 else 0.4)
        for s in range(0, len(tr), batch):
            i = tr[s : s + batch]
            a = fwd(X[i])
            z = a[-1]
            d = ((1 / (1 + np.exp(-np.clip(z, -30, 30))) if logistic else z) - Y[i][:, None]) / len(i)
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
                p -= (lr * (mm / (1 - 0.9**k)) / (np.sqrt(vv / (1 - 0.999**k)) + 1e-8)).astype(np.float32)
        L = loss(va)
        if best is None or L < best[0] * 0.9998:
            best = (L, [p.copy() for p in ps])
            last = ep
        elif ep - last > 4:
            break
    y = Y[va]
    q = min(max(float(y.mean()), 1e-6), 1 - 1e-6) if logistic else 0
    base = float(-(y.mean() * np.log(q) + (1 - y.mean()) * np.log(1 - q))) if logistic else float(np.var(y))
    n = len(w)
    return best[1][:n], best[1][n:], best[0], base


def run(net, X):
    a = X
    for i, (w, b) in enumerate(zip(*net[:2])):
        a = a @ w + b
        a = np.tanh(a) if i < len(net[0]) - 1 else a
    return a[:, 0]


def books(a, b):
    return np.hstack(
        [a[:, H : H + OWN], a[:, -2:], b[:, H : H + OWN], b[:, -2:], a[:, [H + 13, H + 22, H + 25, H + 26]]]
    )  # 双方真实家底 + 时间和地图


def learn(data, name):
    CX, CY, CG = [], [], []
    games = []
    ends = {}
    for n, (g, rows, buys, _) in enumerate(data):
        if g.get('result') is None or not len(rows[0]) or not len(rows[1]):
            continue
        T = [{int(x): i for i, x in enumerate(r[:, 0])} for r in rows]
        ts = np.array(sorted(set(T[0]) & set(T[1])))
        if len(ts) < 3:
            continue
        both = [rows[t][[T[t][x] for x in ts]] for t in (0, 1)]
        games.append((n, ts, both))
        w = [
            both[t][-1, -1] * 1000 + sum(500 * (np.exp(both[t][-1, H + q]) - 1) for q in (9, 10, 11)) + 60 * both[t][-1, -2]
            for t in (0, 1)
        ]
        lead = 0.4 * np.tanh(np.log((w[0] + 1000) / (w[1] + 1000)))  # 没分胜负：看结束时谁的家底大
        ends[n] = [
            (0.5 + (lead if t == 0 else -lead)) if g['result'] == 'draw' else float((g['result'] == 'win') == (g['side'] == t))
            for t in (0, 1)
        ]
        for t in (0, 1):
            CX.append(books(both[t], both[1 - t]))
            CY.append(np.full(len(ts), ends[n][t], np.float32))
            CG.append(np.full(len(ts), n))
    X = np.vstack(CX)
    mu, sd = X.mean(0), X.std(0) + 1e-3
    judge = fit((X - mu) / sd, np.concatenate(CY), np.concatenate(CG), [48], True, seed=1)
    say(f'  裁判：{len(X)} 个时刻，误差 {judge[2]:.3f}（瞎猜 {judge[3]:.3f}）')
    D, V, G = [], [], []
    for n, ts, both in games:
        g, _, buys, _ = data[n]
        for t in (0, 1):
            B = buys[t]
            if not len(B):
                continue
            y = ends[n][t]
            z = run(judge, np.clip((books(both[t], both[1 - t]) - mu) / sd, -4, 4))
            v = 1 / (1 + np.exp(-z))
            end = ts[-1]
            at = lambda s: np.where(s > end, y, np.interp(s, ts, v))
            s = B[:, 0]
            # 买完之后局面变了多少：近看一分半，远看四分钟，再加一点最终胜负
            adv = 0.45 * at(s + 90) + 0.4 * at(s + 240) + 0.15 * y - at(s)
            D.append(B[:, 1:])
            V.append(adv)
            G.append(np.full(len(B), n))
    D = np.vstack(D)
    V = np.concatenate(V).astype(np.float32)
    G = np.concatenate(G)
    if len(D) > 500000:
        i = np.random.default_rng(1).choice(len(D), 500000, replace=False)
        D, V, G = D[i], V[i], G[i]
    m2, s2 = D.mean(0), D.std(0) + 2e-2
    scale = V.std() + 1e-6
    Z = np.clip((D - m2) / s2, -4, 4).astype(np.float32)
    nets = list(ThreadPoolExecutor(3).map(lambda k: fit(Z, V / scale, G, [96, 48], False, epochs=14, seed=k), range(3)))
    f = f'{OUT}/{name}.buy'
    with open(f, 'w') as o:
        L = lambda q: ' '.join(f'{u:.6g}' for u in q)
        o.write(f'{len(nets)}\n')
        for w, b, *_ in nets:
            o.write(f'{len(w)}\n{L(m2)}\n{L(s2)}\n')
            for wi, bi in zip(w, b):
                o.write(f'{len(wi)}\n' + ''.join(L(q) + '\n' for q in wi) + L(bi) + '\n')
    say(
        f'  买手：{len(D)} 次购买，能解释掉 {100 * (1 - np.mean([n[2] for n in nets]) / np.mean([n[3] for n in nets])):.1f}% 的局面变化'
    )
    return f


def exam(f, seeds, level, foe=''):
    jobs = [(m, s, side, [f, foe] if side == 0 else [foe, f], 0, level) for s in seeds for m in names for side in (0, 1)]
    r = many(jobs)
    w = sum(g.get('result') == 'win' for g, *_ in r)
    l = sum(g.get('result') == 'loss' for g, *_ in r)
    lo, hi = arena.wilson(w, len(r))
    what = '手写规则' if foe == 'rules' else f"原版 {['1.0', '1.4', '1.8'][level]} 倍"
    say(f'  考试 对{what}：胜 {w} 负 {l} 平 {len(r) - w - l}，{100 * w / len(r):.0f}%（{100 * lo:.0f}–{100 * hi:.0f}）')
    n = {}
    for *_, tale in r:
        for line in tale.split('\n'):
            if '这一分钟买了：' in line:
                for q in line.split('买了：')[1].split('，'):
                    k, _, c = q.partition('×')
                    n[k] = n.get(k, 0) + int(c or 1)
    say('    每局买：' + '，'.join(f'{k} {v / len(r):.1f}' for k, v in sorted(n.items(), key=lambda q: -q[1])[:22]))
    return r


if __name__ == '__main__':
    try:
        data, minds, seed = [], [], A.first
        for n, N in enumerate(map(int, A.games.split(','))):
            save = f'{OUT}/轮{n}.pkl'
            mine = f'{OUT}/买手{n}.buy'
            if os.path.exists(save) and os.path.exists(mine):
                data.append(pickle.load(open(save, 'rb')))
                minds.append(mine)
                seed += N // len(names) + 1
                say(f'第 {n} 轮已有，跳过')
                continue
            t = time.time()
            jobs = []
            for k in range(N):
                cur = minds[-1] if minds else 'random'
                kind = R.choices('自规原', map(float, A.mix.split(',')))[0]
                foe = {'自': R.choice(minds[-3:] + [cur]) if minds else 'random', '规': 'rules', '原': ''}[kind]
                side = k // 2 % 2
                show = list(map(float, A.show.split(',')))
                if R.random() < show[min(n, len(show) - 1)]:
                    cur, foe, kind = 'rules', '', '原'
                jobs.append(
                    (
                        names[k % len(names)],
                        seed + k // len(names),
                        side,
                        [cur, foe] if side == 0 else [foe, cur],
                        A.explore,
                        R.choice([0, 0, 1, 2]) if kind == '原' else 0,
                    )
                )
            seed += N // len(names) + 1
            new = many(jobs)
            pickle.dump(new, open(save, 'wb'))
            data.append(new)
            vs = [g for g, *_ in new if '' in g['who'] and 'rules' not in g['who']]
            seen = sum(len(b[t]) for g, _, b, _ in new for t in (0, 1) if g['who'][t] in ('', 'rules'))
            say(
                f"\n第 {n} 轮：{N} 局，{time.time() - t:.0f} 秒；出错 {sum(g['error'] for g, *_ in new)}；边学边打时对原版 {sum(g.get('result') == 'win' for g in vs)}/{len(vs)}；看别人买了 {seen} 次"
            )
            t = time.time()
            minds.append(learn([x for d in data[-A.keep :] for x in d], f'买手{n}'))
            say(f'  学习用了 {time.time() - t:.0f} 秒')
            S = range(9000 + 10 * n, 9000 + 10 * n + A.eval)
            r = exam(minds[-1], S, 0)
            exam(minds[-1], S, 2)
            open(f'{OUT}/例子{n}.txt', 'w').write(
                '\n\n'.join(
                    f"{g['map']} 种子{g['seed']} {g.get('result')} {g.get('minutes', 0):.0f}分\n{tale}" for g, *_, tale in r[:6]
                )
            )
        say('\n最后一代，换全新种子：')
        [exam(minds[-1], range(9500 + 50 * q, 9500 + 50 * q + 4), q) for q in (0, 1, 2)]
        exam(minds[-1], range(9700, 9704), 0, 'rules')
    finally:
        shutil.rmtree(frozen, ignore_errors=True)
