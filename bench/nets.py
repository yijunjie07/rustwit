"""训练用的小网络（numpy），和把很多道选择题摊平存放的办法。"""

import pickle

import numpy as np

from records import F, GUESS, MATCH, S


class Net:
    def __init__(s, n, hidden, seed=0):
        r = np.random.default_rng(seed)
        z = [n] + hidden + [1]
        s.mu = np.zeros(n, np.float32)
        s.sd = np.ones(n, np.float32)
        s.w = [r.normal(0, 1 / np.sqrt(z[i]), (z[i], z[i + 1])).astype(np.float32) for i in range(len(z) - 1)]
        s.b = [np.zeros(k, np.float32) for k in z[1:]]
        s.w[-1] *= 0.1
        s.rest()

    def rest(s):
        s.m = [np.zeros_like(p) for p in s.w + s.b]
        s.v = [np.zeros_like(p) for p in s.w + s.b]
        s.k = 0

    def copy(s):
        return pickle.loads(pickle.dumps(s))

    def go(s, X):
        s.a = [np.clip((X - s.mu) / s.sd, -4, 4)]
        for i in range(len(s.w)):
            z = s.a[-1] @ s.w[i] + s.b[i]
            s.a.append(np.tanh(z) if i < len(s.w) - 1 else z)
        return s.a[-1][:, 0]

    def back(s, d, lr, l2=1e-5):
        d = d[:, None].astype(np.float32)
        gw, gb = [0] * len(s.w), [0] * len(s.w)
        for l in reversed(range(len(s.w))):
            gw[l] = s.a[l].T @ d + l2 * s.w[l]
            gb[l] = d.sum(0)
            d = (d @ s.w[l].T) * (1 - s.a[l] ** 2) if l else d
        g = gw + gb
        n = np.sqrt(sum(float((q * q).sum()) for q in g))
        c = min(1, 0.5 / (n + 1e-9))
        s.k += 1
        for p, q, m, v in zip(s.w + s.b, g, s.m, s.v):
            q = q * c
            m *= 0.9
            m += 0.1 * q
            v *= 0.999
            v += 0.001 * q * q
            p -= (lr * (m / (1 - 0.9**s.k)) / (np.sqrt(v / (1 - 0.999**s.k)) + 1e-8)).astype(np.float32)

    def save(s, f):
        L = lambda q: ' '.join(f'{u:.6g}' for u in q)
        with open(f, 'w') as o:
            o.write(f'1\n{len(s.w)}\n{L(s.mu)}\n{L(s.sd)}\n')
            for w, b in zip(s.w, s.b):
                o.write(f'{len(w)}\n' + ''.join(L(q) + '\n' for q in w) + L(b) + '\n')


def wide(net):
    """以前的大脑没有“猜对手”那 8 个数：补上，起初不起作用，靠练习慢慢用起来"""
    if len(net.mu) == S + F:
        return net
    q = net.copy()

    def add(at, n, mu, sd):
        q.mu = np.insert(q.mu, [at] * n, mu).astype(np.float32)
        q.sd = np.insert(q.sd, [at] * n, sd).astype(np.float32)
        q.w[0] = np.insert(q.w[0], [at] * n, 0, axis=0).astype(np.float32)

    if len(q.mu) == S - GUESS + 38:
        add(S - GUESS, GUESS, 1.0, 1.0)
    if len(q.mu) == S + 38:
        add(S + 38, MATCH, 0.4, 0.35)  # 够得着多少敌人、补上多少缺口、会被多少火力打到
    assert len(q.mu) == S + F
    q.rest()
    return q


class Pile:
    """一堆选择题，摊平存放"""

    def __init__(s, C, w=None):
        s.n = np.array([len(c[4]) for c in C])
        s.at = np.r_[0, np.cumsum(s.n)]
        s.x = np.array([c[3] for c in C], np.int16)
        s.f = np.vstack([c[4] for c in C])
        s.y = np.array([c[1] for c in C])
        s.p = np.array([c[2] for c in C], np.float32)
        s.w = np.ones(len(C), np.float32) if w is None else np.asarray(w, np.float32)

    def batch(s, i):
        n = s.n[i]
        st = np.r_[0, np.cumsum(n)[:-1]]
        o = np.repeat(np.arange(len(i)), n)
        j = np.arange(n.sum()) - st[o] + s.at[i][o]
        return np.hstack([s.x[i][o], s.f[j]]).astype(np.float32) / 100, o, st, st + s.y[i]


def soft(q, o, st):
    top = np.maximum.reduceat(q, st)
    e = np.exp(q - top[o])
    return e / np.add.reduceat(e, st)[o]


def scale(net, D):
    i = np.random.default_rng(0).choice(len(D.n), min(8000, len(D.n)), replace=False)
    X = D.batch(i)[0]
    net.mu = X.mean(0)
    net.sd = X.std(0) + 2e-2


def odds(net, D, step=2000):
    """每道题里被选中那项的概率，和整题的分布"""
    r = []
    for k in range(0, len(D.n), step):
        i = np.arange(k, min(k + step, len(D.n)))
        X, o, st, y = D.batch(i)
        r.append(soft(net.go(X), o, st)[y])
    return np.concatenate(r)
