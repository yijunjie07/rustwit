#!/usr/bin/env python3
"""指挥的功劳怎么分才学得到东西？不打局，只用留下的一轮对局。
现在：小队下一次令，拿到的是全军之后的变化。这里比较几种分法，看两半对局各自算出的“该往哪改”像不像。
用法：bench/whose.py 局.pkl 打这些局的指挥.mind [--games 2000 --halves 3]"""

import argparse, os, pickle, sys, time

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
import torch

import general, grand, referee

Tight = general.Tight  # 存档是 general.py 自己存的，读的时候要在这里也找得到
DEV = 'mps' if torch.backends.mps.is_available() else 'cpu'
S, C = general.S, general.C
WAYS = ['现在的分法', '打乱（对照）', '减去局势平均', '只信估分员', '估分员＋真实结果', '只信估分员，分数打乱（对照）']


def critic(X, Y, G, seed):
    """估分员：看局势（和选了什么）猜之后会变好多少。留一成对局不学，只用来挑最好的一遍。返回网络和没学过的局上猜中的比例"""
    r = np.random.default_rng(seed)
    torch.manual_seed(seed)
    u = np.unique(G)
    val = np.isin(G, r.choice(u, len(u) // 10, replace=False))
    x, y = torch.from_numpy(X).to(DEV), torch.from_numpy(Y).to(DEV)
    tr, va = torch.from_numpy(np.where(~val)[0]).to(DEV), torch.from_numpy(np.where(val)[0]).to(DEV)
    net = torch.nn.Sequential(
        torch.nn.Linear(X.shape[1], 128), torch.nn.GELU(), torch.nn.Linear(128, 64), torch.nn.GELU(), torch.nn.Linear(64, 1)
    ).to(DEV)
    op = torch.optim.AdamW(net.parameters(), lr=1e-3, weight_decay=1e-2)
    best, keep = 9e9, None
    for ep in range(12):
        for i in tr[torch.randperm(len(tr), device=DEV)].split(4096):
            loss = ((net(x[i])[:, 0] - y[i]) ** 2).mean()
            op.zero_grad()
            loss.backward()
            op.step()
        with torch.no_grad():
            e = torch.cat([(net(x[i])[:, 0] - y[i]) ** 2 for i in va.split(65536)]).mean().item()
        if e < best:
            best, keep, at = e, {k: v.clone() for k, v in net.state_dict().items()}, ep
        elif ep - at > 2:
            break
    net.load_state_dict(keep)
    return net.eval(), 1 - best / y[va].var().item()


def honest(D, W, A, G, X, XA, mind, took, say):
    """估分员说的对不对：她选命令是按已知概率抽的，所以看它没学过的局里，抽中它说好的命令后局面是否真的变好。
    斜率 1 = 它说好多少就真好多少，0 = 说了等于没说"""
    f = lambda q: torch.from_numpy(q.astype('f4')).to(DEV)
    st = lambda q: (q.mean(0), q.std(0) + 1e-2)
    (mx, sx), (ma, sa) = st(X), st(XA)
    MA, SA = f(ma), f(sa)
    r, u = np.random.default_rng(7), np.unique(G)
    half = (r.permutation(len(u)) % 2)[np.searchsorted(u, G)]
    N = {}
    for z in (0, 1):
        ids = np.where(half == z)[0]
        cut = np.flatnonzero(np.diff(G[ids])) + 1
        at = np.split(ids, cut)
        m = A[ids].copy()
        for one, o in zip(np.split(np.arange(len(ids)), cut), r.permutation(len(at))):
            m[one] = A[at[o][np.linspace(0, len(at[o]) - 1, len(one)).astype(int)]]
        x, xa = (X[ids] - mx) / sx, (XA[ids] - ma) / sa
        N[z] = [critic(x, A[ids], G[ids], z)[0], critic(xa, A[ids], G[ids], z)[0], critic(xa, m, G[ids], z)[0]]
    say('估分员学完，开始在没学过的局上验证')
    rest, adv = np.zeros(len(D), 'f4'), np.zeros((2, len(D)), 'f4')
    with torch.no_grad():
        for z in (0, 1):
            base, *Q = N[1 - z]
            for i in grand.batches(D, W, np.where(half == z)[0], 2048):
                j = torch.from_numpy(i).to(DEV)
                g, k, x, c, n, _ = general.tensors([D[q] for q in i], [W[q] for q in i], DEV)
                p = torch.softmax(mind(g, k, x, c, n)[0] / general.HEAT, 1)
                has = torch.arange(c.shape[1], device=DEV)[None] < n[:, None]
                full = (torch.cat([x[:, None].expand(-1, c.shape[1], -1), c], 2) - MA) / SA
                rest[i] = A[i] - base(f((X[i] - mx) / sx))[:, 0].cpu().numpy()
                for e, q in enumerate(Q):
                    v = q(full)[..., 0].masked_fill(~has, 0)
                    adv[e, i] = (v.gather(1, took[j, None])[:, 0] - (p * v).sum(1)).cpu().numpy()
    at = np.searchsorted(u, G)
    for name, v in zip(('估分员', '分数打乱的估分员（对照）'), adv):
        up, down = np.bincount(at, v * rest), np.bincount(at, v * v)
        k = r.integers(0, len(u), (4000, len(u)))
        lo, hi = np.percentile(up[k].sum(1) / down[k].sum(1), [2.5, 97.5])
        say(
            f'{name}：斜率 {up.sum() / down.sum():+.2f}（{lo:+.2f} 到 {hi:+.2f}，按局算误差）；换命令平均差别 {v.std():.3f}（全军分数的标准差是 1）'
        )


def main():
    p = argparse.ArgumentParser()
    p.add_argument('box')
    p.add_argument('mind')
    p.add_argument('--games', type=int, default=2000)
    p.add_argument('--halves', type=int, default=2)
    p.add_argument('--part', type=float, default=0.2, help='算方向时每局抽几成命令；估分员总是用全部')
    p.add_argument('--check', action='store_true', help='只验证估分员说的对不对')
    p.add_argument('--lams', default='0.6')
    a = p.parse_args()
    t0 = time.time()
    say = lambda *x: print(f'[{time.time() - t0:.0f} 秒]', *x, flush=True)
    data = pickle.load(open(a.box, 'rb'))[: a.games]
    lams = [float(q) for q in a.lams.split(',')]
    D, W, A, G = general.gains(data, referee.judge(data), lams)
    del data
    say(f'{len(np.unique(G))} 局，{len(D)} 次下令')
    X = np.stack([c[3] for c in D]).astype('f4') / 100
    pick = np.stack([c[4].open()[c[1]] for c in D]).astype('f4') / 100
    XA = np.hstack([X, pick])
    sd = lambda q: (q.mean(0), q.std(0) + 1e-2)
    (mx, sx), (ma, sa) = sd(X), sd(XA)
    f = lambda q: torch.from_numpy(q.astype('f4')).to(DEV)
    MA, SA = f(ma), f(sa)
    took = torch.from_numpy(np.array([c[1] for c in D], 'i8')).to(DEV)
    mind = grand.build(96, 3, S=S, A=C).to(DEV)
    mind.load_state_dict(torch.load(a.mind + '.pt', map_location=DEV)['net'])
    if a.check:
        return honest(D, W, A[0], G, X, XA, mind, took, say)
    par = [q for m, q in mind.named_parameters() if not m.startswith('worth')]
    u, res = np.unique(G), {(l, w): [] for l in lams for w in WAYS}
    for h in range(a.halves):
        r = np.random.default_rng(100 + h)
        side = r.permutation(len(u)) % 2
        ways = []
        for z in (0, 1):
            ids = np.where(side[np.searchsorted(u, G)] == z)[0]
            Q, B, mix, fake = [], [], [], []
            for q, lam in enumerate(lams):  # 每一半只用自己的局训练估分员，不偷看另一半
                b, r1 = critic((X[ids] - mx) / sx, A[q, ids], G[ids], h * 10 + z)
                n, r2 = critic((XA[ids] - ma) / sa, A[q, ids], G[ids], h * 10 + z)
                say(
                    f'第 {h + 1} 次对半分，第 {z + 1} 半，看多远 {lam}：只看局势能猜中 {100 * r1:.2f}%，加上选了什么 {100 * r2:.2f}%'
                )
                with torch.no_grad():
                    B.append(torch.cat([b(f((X[i] - mx) / sx))[:, 0] for i in np.array_split(ids, len(ids) // 65536 + 1)]))
                Q.append(n)
                # 对照：整局整局地换成别的局的分数
                g = np.unique(G[ids])
                other = dict(zip(g, r.permutation(g)))
                at = {k: ids[G[ids] == k] for k in g} if q == 0 else at
                m = np.zeros(len(D), 'f4')
                for k in g:
                    o = A[q, at[other[k]]]
                    m[at[k]] = o[np.linspace(0, len(o) - 1, len(at[k])).astype(int)]
                mix.append(f(m))
                n, r3 = critic((XA[ids] - ma) / sa, m[ids], G[ids], h * 10 + z)
                fake.append(n)
                say(f'  对照：分数打乱以后能猜中 {100 * r3:.2f}%')
            AT, base = f(A), [torch.zeros(len(D), device=DEV) for _ in lams]
            for q in range(len(lams)):
                base[q][torch.from_numpy(ids).to(DEV)] = B[q]
            total = None
            for i in grand.batches(D, W, ids[r.random(len(ids)) < a.part], 1024):
                j = torch.from_numpy(i).to(DEV)
                g, k, x, c, m, _ = general.tensors([D[q] for q in i], [W[q] for q in i], DEV)
                l = torch.log_softmax(mind(g, k, x, c, m)[0] / general.HEAT, 1)
                lp, pr = l.gather(1, took[j, None])[:, 0], l.exp()
                has = torch.arange(c.shape[1], device=DEV)[None] < m[:, None]
                L = []
                for q in range(len(lams)):
                    with torch.no_grad():
                        full = torch.cat([x[:, None].expand(-1, c.shape[1], -1), c], 2)
                        guess = lambda n: n((full - MA) / SA)[..., 0].masked_fill(~has, 0)
                        v, v0 = guess(Q[q]), guess(fake[q])
                        v, v0 = (y - (pr * y).sum(1, keepdim=True) for y in (v, v0))
                        mean = base[q][j]
                        rest = AT[q, j] - mean - v.gather(1, took[j, None])[:, 0]
                    model = (pr * v).sum()
                    L += [
                        (lp * AT[q, j]).sum(),
                        (lp * mix[q][j]).sum(),
                        (lp * (AT[q, j] - mean)).sum(),
                        model,
                        model + (lp * rest).sum(),
                        (pr * v0).sum(),
                    ]
                now = []
                for n, y in enumerate(L):
                    y = torch.autograd.grad(y, par, retain_graph=n + 1 < len(L))
                    now.append(torch.cat([w.flatten() for w in y]))
                now = torch.stack(now)
                total = now if total is None else total + now
            ways.append(total.cpu().numpy())
            if DEV == 'mps':
                torch.mps.empty_cache()
        n = 0
        for lam in lams:
            for w in WAYS:
                p1, p2 = ways[0][n], ways[1][n]
                res[lam, w].append(float(p1 @ p2 / (np.linalg.norm(p1) * np.linalg.norm(p2))))
                n += 1
        # 每种分法的方向和“现在的分法”像不像：太不像就可能是估分员自己的偏见
        say('  ' + '；'.join(f'{lam} {w} {v[-1]:.2f}' for (lam, w), v in res.items()))
        s = ways[0] + ways[1]
        for q, lam in enumerate(lams):
            o = s[q * len(WAYS)]
            say(
                f'  看多远 {lam}，和现在的方向相似：'
                + '，'.join(
                    f'{w} {s[q * len(WAYS) + n] @ o / np.linalg.norm(s[q * len(WAYS) + n]) / np.linalg.norm(o):.2f}'
                    for n, w in enumerate(WAYS)
                )
            )
    say('两半相似（几次对半分的平均，最低到最高）')
    for (lam, w), v in res.items():
        print(f'  看多远 {lam} {w:<10} {np.mean(v):.2f}（{min(v):.2f} 到 {max(v):.2f}）')


if __name__ == '__main__':
    main()
