#!/usr/bin/env python3
"""按小队记功行不行得通？只打局、只验证，不训练。
bench/squads.py play 目录 --games 2000 --cloud inf   她打自己，另外记下每个小队每次下令后打掉多少、损失多少
bench/squads.py check 目录                           先看换命令能不能改变小队的战绩，再看对小队好的命令对全军是不是也好
play 要用带记录功能的程序：RW_BUILD=…/build"""

import argparse, collections, glob, os, pickle, random, sys, time

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np

import arena, cloud, general, grand, referee

Tight = general.Tight  # 存档里用到
WINDOWS = (15, 30, 60)  # 下令后看多少秒


def fates(d, n):
    """每次下令之后，当时在这个小队里的兵一共打掉多少、损失多少：[次数, 窗口, (打掉, 损失)]"""
    H = collections.defaultdict(list)
    for l in open(d + '/log/hits.csv'):
        sec, u, dealt, lost = l.split(',')
        H[u].append((int(sec), int(dealt), int(lost)))
    H = {u: np.array(v) for u, v in H.items()}
    r = []
    for t in (0, 1):
        z = np.zeros((n[t], len(WINDOWS), 2), 'f4')
        f = f'{d}/log/team{t}.squads.csv'
        L = open(f).read().split('\n')[:-1] if os.path.exists(f) else []
        assert len(L) == n[t], f'小队记录 {len(L)} 行，命令 {n[t]} 次'
        for k, l in enumerate(L):
            sec, *_, us = l.split(',')
            a = int(sec) // 5 * 5 + 5  # 从下一个 5 秒开始算，下令之前的战绩不会混进来
            for u in us.split():
                if u in H:
                    h = H[u]
                    i = np.searchsorted(h[:, 0], [a] + [a + w for w in WINDOWS])
                    for q in range(len(WINDOWS)):
                        z[k, q] += h[i[0] : i[q + 1], 1:].sum(0)
        r.append(z)
    return r


def play(out, n, mind, jobs):
    os.makedirs(out, exist_ok=True)
    N, old = arena.names(), general.read

    def read(d, mine):
        X, R = old(d, mine)
        try:
            return X, (R, fates(d, [len(c) for c, _ in R]))
        except (OSError, AssertionError) as x:
            print('!! 小队记录不对：', x, flush=True)
            return X, (R, None)

    general.read = read
    her = (general.BRAIN, os.path.abspath(mind), f'0.3/{general.HEAT}', '')
    J = [(N[k % len(N)], 800000 + k // len(N), [her, her], ['-Drwbrain.early=4', '-Drwbrain.fates=true']) for k in range(n)]
    t = time.time()

    def one(j):
        g, (R, F) = general.play(j, [True, True])
        g['fates'] = F
        return g, g.pop('rows'), R, ''

    data = general.many(J, jobs, one)
    good = [q for q in data if not q[0]['error'] and q[0]['fates']]
    pickle.dump(good, open(out + '/局.pkl.tmp', 'wb'))
    os.replace(out + '/局.pkl.tmp', out + '/局.pkl')
    print(
        f'{len(good)}/{n} 局能用，{time.time() - t:.0f} 秒，{sum(len(c) for _, _, R, _ in good for c, _ in R)} 次下令', flush=True
    )


def check(out, mind, part):
    import torch
    from whose import DEV, critic

    t0 = time.time()
    L = open(out + '/验证.txt', 'a')

    def say(*x):
        print(f'[{time.time() - t0:.0f} 秒]', *x, flush=True)
        print(*x, file=L, flush=True)

    referee.say = say
    data = [q for f in sorted(glob.glob(out + '/局*.pkl')) for q in pickle.load(open(f, 'rb'))]
    D, W, A, G = general.gains(data, referee.judge(data), [0.3, 0.6])
    Z, E = [], []
    for n, _, _, e in referee.games_of(data):
        for t in (0, 1):
            if data[n][2][t][0]:
                Z.append(data[n][0]['fates'][t])
                E.append(np.full(len(Z[-1]), e[t], 'f4'))
    Z, E = np.concatenate(Z) / 1000, np.concatenate(E)
    assert len(Z) == len(D)
    del data
    r = np.random.default_rng(7)
    keep = np.where(r.random(len(D)) < part)[0]
    D, W, G, A, Z, E = [D[k] for k in keep], [W[k] for k in keep], G[keep], A[:, keep], Z[keep], E[keep]
    say(f'{len(np.unique(G))} 局，{len(D)} 次下令；60 秒里打过仗的占 {100 * (Z[:, -1].sum(1) > 0).mean():.0f}%')
    norm = lambda v: ((v - v.mean()) / (v.std() + 1e-6)).astype('f4')
    local = {f'小队 {w} 秒净赚': norm(np.clip(Z[:, q, 0] - Z[:, q, 1], -5, 5)) for q, w in enumerate(WINDOWS)}
    team = {'全军（近）': A[0], '全军（远）': A[1], '最后输赢': norm(E)}
    goal = {**local, **team}
    X = np.stack([c[3] for c in D]).astype('f4') / 100
    XA = np.hstack([X, np.stack([c[4].open()[c[1]] for c in D]).astype('f4') / 100])
    st = lambda q: (q.mean(0), q.std(0) + 1e-2)
    (mx, sx), (ma, sa) = st(X), st(XA)
    f = lambda q: torch.from_numpy(q.astype('f4')).to(DEV)
    MA, SA = f(ma), f(sa)
    took = np.array([c[1] for c in D])
    net = grand.build(96, 3, S=general.S, A=general.C).to(DEV)
    net.load_state_dict(torch.load(mind + '.pt', map_location=DEV)['net'])
    u = np.unique(G)
    at = np.searchsorted(u, G)
    half = (r.permutation(len(u)) % 2)[at]
    cut = lambda v: np.split(v, np.flatnonzero(np.diff(G[v])) + 1)
    N = {}
    for z in (0, 1):
        ids = np.where(half == z)[0]
        x, xa = (X[ids] - mx) / sx, (XA[ids] - ma) / sa
        g = cut(ids)
        base, Q = {}, {}
        for k, y in goal.items():
            base[k], r1 = critic(x, y[ids], G[ids], z)
            if k in local:
                Q[k], r2 = critic(xa, y[ids], G[ids], z)
                say(f'  第 {z + 1} 半，{k}：只看局势能猜中 {100 * r1:.1f}%，加上选了什么 {100 * r2:.1f}%')
        y = list(local.values())[-1]  # 对照：整局的分数换成别的局的
        m = np.concatenate([y[g[o][np.linspace(0, len(g[o]) - 1, len(q)).astype(int)]] for q, o in zip(g, r.permutation(len(g)))])
        Q['分数打乱（对照）'] = critic(xa, m, G[ids], z)[0]
        N[z] = base, Q
    say('估分员学完，在没学过的局上验证')
    rest = {k: np.zeros(len(D), 'f4') for k in goal}
    adv = {k: np.zeros(len(D), 'f4') for k in N[0][1]}
    with torch.no_grad():
        for z in (0, 1):
            base, Q = N[1 - z]
            ids = np.where(half == z)[0]
            for i in np.array_split(ids, len(ids) // 65536 + 1):
                x = f((X[i] - mx) / sx)
                for k in goal:
                    rest[k][i] = goal[k][i] - base[k](x)[:, 0].cpu().numpy()
            for i in grand.batches(D, W, ids, 2048):
                g, n, x, c, m, _ = general.tensors([D[q] for q in i], [W[q] for q in i], DEV)
                p = torch.softmax(net(g, n, x, c, m)[0] / general.HEAT, 1)
                has = torch.arange(c.shape[1], device=DEV)[None] < m[:, None]
                full = (torch.cat([x[:, None].expand(-1, c.shape[1], -1), c], 2) - MA) / SA
                j = torch.from_numpy(took[i]).to(DEV)[:, None]
                for k, q in Q.items():
                    v = q(full)[..., 0].masked_fill(~has, 0)
                    adv[k][i] = (v.gather(1, j)[:, 0] - (p * v).sum(1)).cpu().numpy()
    pick = r.integers(0, len(u), (2000, len(u)))
    say('表里是斜率（95% 范围，按局算误差）。1 = 估分员说好多少就真好多少，0 = 没用，负数 = 反而有害')
    for k, v in adv.items():
        say(f'{k}：估分员觉得换命令平均差 {v.std():.3f}')
        for y in ([k] if k in goal else []) + list(team):
            up, down = np.bincount(at, v * rest[y], len(u)), np.bincount(at, v * v, len(u))
            lo, hi = np.percentile(up[pick].sum(1) / down[pick].sum(1), [2.5, 97.5])
            say(f'    对 {y}：{up.sum() / down.sum():+.3f}（{lo:+.3f} 到 {hi:+.3f}）{"  ←" if lo > 0 or hi < 0 else ""}')


def main():
    p = argparse.ArgumentParser()
    p.add_argument('what', choices=['play', 'check'])
    p.add_argument('out')
    p.add_argument('--mind', default=general.B + '指挥-模仿.mind')
    p.add_argument('--games', type=int, default=2000)
    p.add_argument('--hold', type=int, default=8)
    p.add_argument('--jobs', type=int, default=4)
    p.add_argument('--part', type=float, default=0.5, help='check 时抽几成命令')
    p.add_argument('--cloud', type=float, default=0)
    a = p.parse_args()
    general.HOLD = a.hold
    if a.cloud:
        cloud.SKIP += ['*.buys', '*.fields', '*.done.csv', '*deeds.csv']
        cloud.start(a.cloud)
    play(a.out, a.games, a.mind, a.jobs) if a.what == 'play' else check(a.out, a.mind, a.part)


if __name__ == '__main__':
    main()
