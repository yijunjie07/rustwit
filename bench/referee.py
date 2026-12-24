"""裁判：看双方真实家底估计谁会赢，再算每次选择之后局面变好还是变坏。只在训练里用，大脑看不到。"""

import numpy as np

from nets import Net
from records import H, OWN, S, fights

say = print  # 训练脚本会换成“同时写进过程.txt”
TRY = ':1.5'  # 带这个尾巴的是她自己在试新买法，要拿来学；陪练的偏好没有这个尾巴


def its(w, mine):
    return w == mine or w.startswith(mine + '@') and w.endswith(TRY)


def books(a, b):
    return np.hstack([a[:, H : H + OWN], a[:, -2:], b[:, H : H + OWN], b[:, -2:], a[:, [H + 13, H + 22, H + 25, H + 26]]])


def end(g, both):
    w = [
        both[t][-1, -1] * 1000 + sum(500 * (np.exp(both[t][-1, H + q]) - 1) for q in (9, 10, 11)) + 60 * both[t][-1, -2]
        for t in (0, 1)
    ]
    lead = 0.15 * np.tanh(np.log((w[0] + 1000) / (w[1] + 1000)))
    return [
        (0.4 + (lead if t == 0 else -lead)) if g['result'] == 'draw' else float((g['result'] == 'win') == (g['side'] == t))
        for t in (0, 1)
    ]


def games_of(data):
    r = []
    for n, (g, X, C, _) in enumerate(data):
        if g.get('result') is None or not len(X[0]) or not len(X[1]):
            continue
        T = [{int(x): i for i, x in enumerate(q[:, 0])} for q in X]
        ts = np.array(sorted(set(T[0]) & set(T[1])))
        if len(ts) >= 3:
            both = [X[t][[T[t][x] for x in ts]] for t in (0, 1)]
            r.append((n, ts, both, end(g, both)))
    return r


def judge(data):
    gs = games_of(data)
    X = np.vstack([books(b[t], b[1 - t]) for _, _, b, _ in gs for t in (0, 1)]).astype(np.float32)
    Y = np.concatenate([np.full(len(ts), e[t]) for _, ts, _, e in gs for t in (0, 1)]).astype(np.float32)
    G = np.concatenate([np.full(len(ts), n) for n, ts, _, _ in gs for t in (0, 1)])
    net = Net(X.shape[1], [48], 1)
    net.mu = X.mean(0)
    net.sd = X.std(0) + 1e-3
    r = np.random.default_rng(5)
    val = np.isin(G, r.choice(np.unique(G), max(1, len(gs) // 6), replace=False))
    tr, va = np.where(~val)[0], np.where(val)[0]
    best = (9, None)
    last = 0
    for ep in range(25):
        r.shuffle(tr)
        for k in range(0, len(tr), 512):
            i = tr[k : k + 512]
            z = net.go(X[i])
            net.back((1 / (1 + np.exp(-z)) - Y[i]) / len(i), 0.002)
        z = net.go(X[va])
        l = float(np.mean(np.log1p(np.exp(-np.abs(z))) + np.maximum(z, 0) - Y[va] * z))
        if l < best[0] - 2e-4:
            best = (l, net.copy())
            last = ep
        elif ep - last > 3:
            break
    y = Y[va].mean()
    say(f'  裁判：误差 {best[0]:.3f}（瞎猜 {-(y * np.log(y) + (1 - y) * np.log(1 - y)):.3f}）')
    return best[1]


def gains(data, ref, mine, lam=0.9):
    """每次选择之后局面变好多少：近的多算、远的少算，最后接上真实胜负"""
    C, V, G, W = [], [], [], []
    for n, ts, both, e in games_of(data):
        g, _, ch, _ = data[n]
        for t in (0, 1):
            if not its(g['who'][t], mine) or not ch[t]:
                continue
            v = np.r_[1 / (1 + np.exp(-ref.go(books(both[t], both[1 - t]).astype(np.float32)))), e[t]]
            d = np.diff(v)
            a = np.zeros(len(d) + 1)
            for k in reversed(range(len(d))):
                a[k] = d[k] + lam * a[k + 1]
            did = {row: min(v / cost, 6) - (dead >= 0) for row, ty, cost, _, dead, v in g['deeds'][t] if cost > 0}
            for q, c in enumerate(ch[t]):
                if c[2] > 0:
                    C.append(c)
                    V.append(np.interp(c[0], ts, a[:-1]))
                    G.append(n)
                    W.append(did.get(q, np.nan) if fights(c[4][c[1]]) else np.nan)
    return C, np.array(V, np.float32), np.array(G), np.array(W, np.float32)


def credit(C, W, G):
    """这个单位比“同样局势下一般的单位”多打掉多少：先学会每种局势的平均数，再看差多少。不打仗的东西不记这项分"""
    i = np.where(~np.isnan(W))[0]
    X = np.array([C[k][3] for k in i], np.float32) / 100
    y = W[i]
    m, sd = y.mean(), y.std() + 1e-6
    net = Net(S, [32], 2)
    net.mu = X.mean(0)
    net.sd = X.std(0) + 2e-2
    rr = np.random.default_rng(4)
    a = np.zeros(len(W), np.float32)
    fold = G[i] % 2
    for h in (0, 1):  # 用另一半对局算平均数，免得自己给自己打分
        q = net.copy()
        tr = np.where(fold != h)[0]
        for ep in range(8):
            rr.shuffle(tr)
            for k in range(0, len(tr), 512):
                j = tr[k : k + 512]
                q.back((q.go(X[j]) - (y[j] - m) / sd) / len(j), 0.002)
        z = np.where(fold == h)[0]
        a[i[z]] = (y[z] - m) / sd - q.go(X[z])
    say(f'  战绩：{len(i)} 个单位对上了账，平均每花 1 块打掉 {np.mean([w for w in y]) + 0:.2f}（已减去阵亡）')
    return np.clip(a, -3, 3)
