"""画战略地图（atlas.py fit 用）：每一局是“打法甲 对 打法乙 在某张图上谁赢”，从里面同时学四样东西：
总的来说哪里强；走多远开始变差；每张图各偏爱什么；谁克谁（甲对乙好、乙对丙好、丙又对甲好那种，单看强弱解释不了的部分）。
每一样都只在没学过的局上算数：加上它以后，猜输赢有没有更准。"""

import json, time

import numpy as np

import atlas, whims

rng = np.random.default_rng(3)


def load(out, src=None):
    """返回 图、两边的打法、谁赢、两边的行为；src：再加上以前的海选（对手是原来的她，多一列“添乱的部分有多大”）"""
    M, R = atlas.Map(out), [json.loads(l) for l in open(out + '/对局.jsonl') if l.endswith('\n')]
    m, a, b = [r['map'] for r in R], np.array([r['z'][0] for r in R]), np.array([r['z'][1] for r in R])
    y, junk = np.array([r['win'] for r in R]), np.zeros(len(R))
    if src:
        W = np.load(src + '/性子.npz')['W'].astype(float)
        P, L = np.array([M.back(w) for w in W]), np.linalg.norm(W / M.sd, axis=1)
        J = np.sqrt(np.maximum(L**2 - (P**2).sum(1), 0))
        for g in atlas.games(src):
            w, q, _, t = g['key']
            m.append(q)
            z = (P[w], np.zeros(M.dim))
            a, b = a, b
            R.append((z[t], z[1 - t], g['score'] if t == 0 else 1 - g['score'], J[w] ** 2 * (1 if t == 0 else -1)))
        old = R[len(y) :]
        a, b = np.vstack([a, [q[0] for q in old]]), np.vstack([b, [q[1] for q in old]])
        y, junk = np.r_[y, [q[2] for q in old]], np.r_[junk, [q[3] for q in old]]
        R = R[: len(y) - len(old)]
    return M, np.array(m), a, b, y, junk, R


def blocks(m, a, b, junk, maps, scale):
    """各块特征：每列大致一样大"""
    a, b = a / scale, b / scale
    d = a.shape[1]
    I, J = np.triu_indices(d)
    I2, J2 = np.triu_indices(d, 1)
    D = (m[:, None] == np.array(maps)[None]).astype(float)
    F = {
        '图': np.c_[D, junk / 100],
        '强弱': a - b,
        '走多远': a[:, I] * a[:, J] - b[:, I] * b[:, J],
        '看图': (D[:, :, None] * (a - b)[:, None]).reshape(len(a), -1),
        '看座位': (D[:, :, None] * (a + b)[:, None]).reshape(len(a), -1),  # 同一张图，坐 0 号位和 1 号位各偏爱什么
        '相克': a[:, I2] * b[:, J2] - a[:, J2] * b[:, I2],
    }
    return F


def solve(X, y, lam, w0=None, steps=12):
    """逻辑回归，每列有自己的收缩力度"""
    w = np.zeros(X.shape[1]) if w0 is None else w0.copy()
    for _ in range(steps):
        p = 1 / (1 + np.exp(-X @ w))
        s = np.maximum(p * (1 - p), 1e-4)
        g = X.T @ (y - p) - lam * w
        step = np.linalg.solve((X * s[:, None]).T @ X + np.diag(lam), g)
        w += step
        if np.abs(step).max() < 1e-4:
            break
    return w


def loss(X, y, w):
    z = X @ w
    return np.logaddexp(0, z) - y * z


GRID = {
    '图': [1.0],
    '强弱': [10, 30, 100, 300],
    '走多远': [300, 1000, 3000, 10000],
    '看图': [300, 1000, 3000, 10000],
    '看座位': [300, 1000, 3000, 10000],
    '相克': [300, 1000, 3000, 10000],
}


def cross(F, y, use, lam, fold, k=5):
    """没学过的局上，每局猜错多少"""
    X, L = np.hstack([F[q] for q in use]), np.concatenate([np.full(F[q].shape[1], float(lam[q])) for q in use])
    out = np.zeros(len(y))
    for j in range(k):
        te = fold == j
        out[te] = loss(X[te], y[te], solve(X[~te], y[~te], L))
    return out


def fit(out, src=None):
    t0 = time.time()
    M, m, a, b, y, junk, R = load(out, src)
    maps, scale = sorted(set(m)), np.r_[np.full(M.n, 3.3), np.ones(M.dim - M.n)]
    F, new = blocks(m, a, b, junk, maps, scale), len(R)
    print(f'{new} 局新的，{len(y) - new} 局海选的；每局双方平均离原来的她 {np.linalg.norm(a[:new, : M.n], axis=1).mean():.1f}')
    fold = rng.integers(0, 5, len(y))
    lam, use = {q: v[0] for q, v in GRID.items()}, ['图']
    base = cross(F, y, use, lam, fold)
    val = np.arange(len(y)) < new  # 只在新打的局上算准不准
    print(f'只知道是哪张图：每局误差 {base[val].mean():.4f}')
    for q in ('强弱', '走多远', '看图', '看座位', '相克'):
        best = min((cross(F, y, use + [q], {**lam, q: v}, fold)[val].mean(), v) for v in GRID[q])
        lam[q] = best[1]
        e = cross(F, y, use + [q], lam, fold)
        d = (base - e)[val]
        t = d.mean() / (d.std() / len(d) ** 0.5)
        print(
            f'加上“{q}”（收缩 {best[1]}）：误差 {e[val].mean():.4f}，少了 {1e3 * d.mean():.2f}/千（t = {t:.1f}）{"  ← 真的" if t > 2 else ""}'
        )
        if t > 1:
            use, base = use + [q], e
    X, L = np.hstack([F[q] for q in use]), np.concatenate([np.full(F[q].shape[1], float(lam[q])) for q in use])
    w, at, W = solve(X, y, L), 0, {}
    for q in use:
        W[q] = w[at : at + F[q].shape[1]]
        at += F[q].shape[1]
    np.savez(out + '/地图.npz', maps=maps, scale=scale, use=use, **{'w_' + q: v for q, v in W.items()})
    print(f'{time.time() - t0:.0f} 秒')
    return W


class Chart:
    """画好的地图：某个打法在某张图上比原来的她强多少（对数几率）"""

    def __init__(s, out):
        q = np.load(out + '/地图.npz')
        s.maps, s.scale, s.W = [str(v) for v in q['maps']], q['scale'], {k[2:]: q[k] for k in q.files if k.startswith('w_')}

    def worth(s, Z, k=None, seat=None):
        """k：第几张图；None = 九张平均。seat：坐 0 号还是 1 号位"""
        Z = np.atleast_2d(Z) / s.scale
        I, J = np.triu_indices(Z.shape[1])
        v = Z @ s.W['强弱']
        if '走多远' in s.W:
            v = v + (Z[:, I] * Z[:, J]) @ s.W['走多远']
        if '看图' in s.W:
            H = s.W['看图'].reshape(len(s.maps), -1)
            v = v + Z @ (H.mean(0) if k is None else H[k])
        if '看座位' in s.W and k is not None and seat is not None:
            v = v + Z @ s.W['看座位'].reshape(len(s.maps), -1)[k] * (1 if seat == 0 else -1)
        return v

    def best(s, far, k=None, seat=None, tries=24, steps=400, avoid=(), gap=0.0):
        """离原来的她不超过 far 的地方里最强的一点；avoid、gap：离这些点至少多远"""
        top, r = (-9e9, None), np.random.default_rng(0)
        n = len(s.scale) - len(atlas.GENES)

        def inside(z):
            l = np.linalg.norm(z[:n])
            z[:n] *= min(1, far / (l + 1e-9))
            z[n:] = np.clip(z[n:], -1.5, 1.5)
            for q in avoid:
                d = z - q
                l = np.linalg.norm(d[:n])
                if l < gap:
                    z[:n] = q[:n] + d[:n] * gap / (l + 1e-9)
            return z

        for _ in range(tries):
            z = inside(r.normal(size=len(s.scale)) * s.scale)
            for i in range(steps):
                e = np.eye(len(z)) * 1e-2
                g = (s.worth(z + e, k, seat) - s.worth(z - e, k, seat)) / 2e-2 * s.scale**2
                z = inside(z + g / (np.linalg.norm(g / s.scale) + 1e-9) * 1.5 * (1 - i / steps))
            v = s.worth(z, k, seat)[0]
            if v > top[0]:
                top = v, z
        return top


def habits(R, dim):
    """打法 → 行为：每个方向让她多做什么、少做什么（每局的波动为 1）"""
    Z = np.array([z for r in R for z in r['z']])
    n = max(len(q) for r in R[:50] for q in r['me'] if q)
    Y = np.array([(r['me'][t] or [np.nan] * n) + (r['go'][t] or [np.nan] * 43) for r in R for t in (0, 1)], float)
    who = np.array([(r['map'], t) for r in R for t in (0, 1)], dtype=object)
    B = np.zeros((dim, Y.shape[1]))
    for k in range(Y.shape[1]):
        ok, v = ~np.isnan(Y[:, k]), Y[:, k].copy()
        for q in {tuple(x) for x in who}:
            i = ok & (who[:, 0] == q[0]) & (who[:, 1] == q[1])
            v[i] -= v[i].mean()
        v /= v[ok].std() + 1e-9
        B[:, k] = np.linalg.solve(Z[ok].T @ Z[ok] + 50 * np.eye(dim), Z[ok].T @ v[ok])
    return B


def tell(v, n=6):
    """一串行为变化说成人话"""
    names = [f'{t // 60} 分{whims.NAMES[c]}' for t in whims.LOOK for c in range((len(v) - 43) // 3)]
    names += [f'{t}{g}' for t in ('开局', '中期', '后期') for g in whims.GO] + ['第一次过半场']
    return '，'.join(f'{names[k]}{v[k]:+.1f}' for k in np.argsort(-np.abs(v))[:n])
