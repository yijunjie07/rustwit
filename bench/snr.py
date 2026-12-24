#!/usr/bin/env python3
"""学习信号有多可靠：同一批对局分成两半，各算一次“该往哪改”，看方向像不像。不训练，不改任何大脑。
用法：bench/snr.py 大脑.mind 第七期.buy 对手.guess 小脑.net 局数 [存数据.pkl]"""

import sys, os, pickle, random, time

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import grand, numpy as np


def main():
    f, rival, guess, hands = map(os.path.abspath, sys.argv[1:5])
    n = int(sys.argv[5])
    keep = sys.argv[6] if len(sys.argv) > 6 else ''
    argv = sys.argv[:1]
    sys.argv = argv
    import referee, school, arena, torch

    referee.say = print
    arena.crew.start(6)
    more = [f'-Drwbrain.micro.{t}={hands}' for t in (0, 1)]
    R = random.Random(77)
    N = arena.names()
    J = []
    t = time.time()
    if keep and os.path.exists(keep):
        D = pickle.load(open(keep, 'rb'))
    else:
        for k in range(n):
            foe = R.choice(
                [
                    f,
                    f,
                    rival,
                    R.choice([f, rival]) + '@' + R.choice(school.MANIA),
                    R.choice([f, rival]) + R.choice(list(grand.FOUND.values())),
                ]
            )
            s = k % 2
            J.append((N[k % len(N)], 700000 + k // len(N), s, [f, foe] if s == 0 else [foe, f], 0, guess, more))
        D = grand.many(J)
        for g, *_ in D:
            g['who'] = [os.path.basename(w) for w in g['who']]
        if keep:
            pickle.dump(D, open(keep, 'wb'))
    print(f'{len(D)} 局，{time.time() - t:.0f} 秒，出错 {sum(bool(g["error"]) for g, *_ in D)}', flush=True)
    data = [(g, X, [[(*c, w) for c, w in zip(C[s], W[s])] for s in (0, 1)], '') for g, X, C, W in D if not g['error']]
    ref = referee.judge(data)
    # 多早就看得出胜负
    H = {m: [] for m in (1, 2, 3, 4, 6, 8, 10, 12)}
    for _, ts, both, e in referee.games_of(data):
        if e[0] not in (0.0, 1.0):
            continue
        v = 1 / (1 + np.exp(-ref.go(referee.books(both[0], both[1]).astype(np.float32))))
        for m in H:
            if ts[-1] >= m * 60:
                H[m].append((np.interp(m * 60, ts, v) > 0.5) == (e[0] == 1))
    print('裁判在第几分钟就猜对胜负：' + ' '.join(f'{m}分 {100 * np.mean(h):.0f}%({len(h)})' for m, h in H.items() if h))
    dev = 'mps'
    mind = grand.load(f, dev)

    def grads(C, A, G):
        """每 1/16 的对局一份方向，之后随意拼成两半"""
        W = [c[5] for c in C]
        took = torch.from_numpy(np.array([c[1] for c in C], 'i8')).to(dev)
        A = torch.from_numpy(A.astype('f4')).to(dev)
        u = np.unique(G)
        part = np.random.default_rng(1).permutation(len(u)) % 16
        part = part[np.searchsorted(u, G)]
        out = []
        for p in range(16):
            ids = np.where((part == p) & (np.abs(A.cpu().numpy()) > 0))[0]
            mind.zero_grad()
            for i in grand.batches(C, W, ids, 1024):
                g, k, x, c, m = grand.tensors([C[q] for q in i], [W[q] for q in i], dev)
                j = torch.from_numpy(i).to(dev)
                l = torch.log_softmax(mind(g, k, x, c, m)[0], 1).gather(1, took[j, None])[:, 0]
                (-(l * A[j]).sum()).backward()
            out.append(torch.cat([q.grad.flatten() for q in mind.parameters() if q.grad is not None]).cpu().numpy())
        out = np.array(out)
        r = np.random.default_rng(0)
        cs = []
        for _ in range(200):
            o = r.permutation(16)
            a, b = out[o[:8]].sum(0), out[o[8:]].sum(0)
            cs.append(a @ b / np.linalg.norm(a) / np.linalg.norm(b))
        c = np.mean(cs)
        return c, 2 * c / (1 + c)

    mine = os.path.basename(f)
    z = lambda a: (a - a.mean()) / (a.std() + 1e-6)
    for lam in (0.9, 0.6, 1.0):
        C, V, G, U = referee.gains(data, ref, mine, lam)
        if lam == 0.9:
            cr = referee.credit(C, U, G)
            print(f'{len(C)} 次选择')
            cl = np.clip(z(V), -3, 3)
            v = V
            print('同一局里相邻两次选择拿到的分有多像：%.2f' % np.corrcoef(V[:-1][G[1:] == G[:-1]], V[1:][G[1:] == G[:-1]])[0, 1])
            T = {
                '现在的用法': z(cl + 0.15 * cr),
                '只看局面变化': cl,
                '只看单位战绩': cr,
                '只留变化最大的25%': np.where(np.abs(cl) >= np.quantile(np.abs(cl), 0.75), cl, 0),
            }
        else:
            T = {f'局面变化，看得{"近" if lam < 0.9 else "到终局"}': np.clip(z(V), -3, 3)}
        for name, A in T.items():
            c, full = grads(C, A, G)
            print(f'{name}：两半方向相似 {c:.3f}，整批可靠度约 {full:.2f}', flush=True)
    C, V, G, U = referee.gains(data, ref, mine)
    r = np.random.default_rng(3)
    c, full = grads(C, r.permutation(np.clip(z(V), -3, 3)), G)
    print(f'对照（分数打乱）：{c:.3f}')


main()
