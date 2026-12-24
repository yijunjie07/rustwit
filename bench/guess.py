#!/usr/bin/env python3
"""教大脑猜对手：只凭见过的东西，估计迷雾后面一共有多少轻坦克、重坦克、远程、悬浮、空军、海军、炮塔、能防空的。
用法：.venv/bin/python bench/guess.py 大脑.buy 输出.guess [局数]"""

import sys, os, argparse, tempfile, shutil, time, numpy as np

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import arena, school
from concurrent.futures import ThreadPoolExecutor

K, E = 8, 34
NAME = ['轻坦克', '重坦克', '远程', '悬浮', '空军', '海军', '炮塔', '能防空']


def sight(f):
    try:
        return np.array([r for r in (l.split(',') for l in open(f)) if len(r) == 1 + E + K], np.float32).reshape(-1, 1 + E + K)
    except OSError:
        return np.zeros((0, 1 + E + K), np.float32)


def pairs(d):
    """[(我方看到的, 对方真有的)]，两边都算"""
    s = [sight(f'{d}/log/team{t}.sight.csv') for t in (0, 1)]
    r = []
    for t in (0, 1):
        o = {int(x[0]): x for x in s[1 - t]}
        q = [(x[1 : 1 + E], o[int(x[0])][1 + E :]) for x in s[t] if int(x[0]) in o and x[0] >= 60]
        if q:
            r.append((np.array([a for a, _ in q]), np.array([b for _, b in q])))
    return r


def fit(X, Y, G):
    """每类一个小网络；留六分之一的局不看，用来验证"""
    r = np.random.default_rng(1)
    val = np.isin(G, r.choice(np.unique(G), len(np.unique(G)) // 6, replace=False))
    tr, va = np.where(~val)[0], np.where(val)[0]

    def one(k):
        q = np.random.default_rng(k)
        net = school.Net(E, [32], k)
        net.mu = X.mean(0)
        net.sd = X.std(0) + 2e-2
        net.b[-1][:] = Y[tr, k].mean()
        best = (9e9, None)
        last = 0
        t = tr.copy()
        for ep in range(40):
            q.shuffle(t)
            for i in range(0, len(t), 256):
                j = t[i : i + 256]
                net.back((net.go(X[j]) - Y[j, k]) / len(j), 0.003 if ep < 12 else 0.001)
            l = float(np.mean((np.maximum(0, net.go(X[va])) - Y[va, k]) ** 2))
            if l < best[0] - 1e-4:
                best = (l, net.copy())
                last = ep
            elif ep - last > 5:
                break
        return best

    B = list(ThreadPoolExecutor(4).map(one, range(K)))
    print(f'{len(X)} 个时刻，{len(np.unique(G))} 局；没见过的局里，误差（越小越准）')
    for k in range(K):
        y = Y[va, k]
        print(
            f"  {NAME[k]}：猜 {B[k][0] ** 0.5:.2f}  只看眼前记得的 {np.mean((X[va, k] - y) ** 2) ** 0.5:.2f}  见过的全加起来 {np.mean((X[va, K + k] - y) ** 2) ** 0.5:.2f}  乱猜平均数 {y.std():.2f}"
        )
    return [n for _, n in B]


def save(nets, f):
    L = lambda q: ' '.join(f'{u:.6g}' for u in q)
    with open(f, 'w') as o:
        o.write(f'{len(nets)}\n')
        for s in nets:
            o.write(f'{len(s.w)}\n{L(s.mu)}\n{L(s.sd)}\n')
            for w, b in zip(s.w, s.b):
                o.write(f'{len(w)}\n' + ''.join(L(q) + '\n' for q in w) + L(b) + '\n')


if __name__ == '__main__':
    me, out, N = os.path.abspath(sys.argv[1]), sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 400
    names = [
        m
        for m in sorted(os.listdir(arena.MAPS))
        if m.startswith('[p2]') and m.endswith('.tmx') and any(q in m for q in school.A.maps.split(','))
    ]
    R = school.R
    t0 = time.time()

    def go(k):
        side = k // 2 % 2
        kind = k % 5
        foe = (
            me + '@' + school.MANIA[k // 5 % 6]
            if kind < 2
            else ''
            if kind == 2
            else me
            if kind == 3
            else 'rules:' + school.STYLE[k // 5 % len(school.STYLE)]
        )
        who = [me, foe] if side == 0 else [foe, me]
        a = argparse.Namespace(
            work=tempfile.mkdtemp(prefix='rwg-', dir='/tmp'),
            min=20,
            plan='',
            versus=None if foe == '' else foe[6:] if foe.startswith('rules') else '',
        )
        a.extra = lambda s: (
            ['-Drwbrain.rows=true']
            + [f'-Drwbrain.mind.{t}=fixed' for t in (0, 1)]
            + [
                q
                for t in (0, 1)
                if who[t] and not who[t].startswith('rules')
                for q in (f"-Drwbrain.buy.{t}={who[t].split('@')[0]}", f"-Drwbrain.mania.{t}={(who[t] + '@').split('@')[1]}")
            ]
        )
        g = arena.play((names[k % len(names)], 40000 + k, side, k // 5 % 3 if foe == '' else 0, a))
        p = pairs(g['dir'])
        shutil.rmtree(a.work)
        return p, g['error']

    arena.crew.start(int(os.environ.get('JOBS', 8)))
    with ThreadPoolExecutor(64) as ex:
        P = list(ex.map(go, range(N)))
    X = np.vstack([a for p, _ in P for a, _ in p])
    Y = np.vstack([b for p, _ in P for _, b in p])
    G = np.concatenate([np.full(len(a), n) for n, (p, _) in enumerate(P) for a, _ in p])
    print(f'{N} 局，{time.time() - t0:.0f} 秒，出错 {sum(e for _, e in P)}')
    save(fit(X, Y, G), out)
