"""画战略地图（atlas.py fit 用）：每一局是“打法甲 对 打法乙 在某张图上谁赢”，从里面同时学几样东西：
总的来说哪里强；走多远开始变差；每张图、每个出生点各偏爱什么；谁克谁（单看强弱解释不了的部分）。
每一样都只在没学过的局上算数：加上它以后，猜输赢有没有更准。"""

import collections, json, time

import numpy as np

import atlas, whims

rng = np.random.default_rng(3)


def effect(M, Z):
    """一个点里真正起作用的量，每个大约以 1 为单位：没有分工时，第二套性子写什么都不算数"""
    Z = np.atleast_2d(np.asarray(Z, float))
    if M.role is None:
        return Z / np.r_[np.full(M.n, 3.3), np.ones(len(M.genes_))]
    p = [Z[:, M.at[k] : M.at[k + 1]] for k in range(len(M.at) - 1)]
    share = p[4].mean(1, keepdims=True)
    if 'ahead' in M.yes:  # 先出发只有不冻钱时才算数
        p[6] = p[6].copy()
        p[6][:, M.yes.index('ahead')] *= p[6][:, M.yes.index('keep')]
    # 爱不爱敌后，只有允许敌后建造时才算数
    more = [p[7][:, :1] / 0.2, p[7][:, 1:2] * p[6][:, 2:3], p[7][:, 2:] / 1.5] if M.fund else []
    if M.sites:
        more.append(np.minimum(p[8], 3))
    return np.hstack(
        [p[0] / 3.3, p[1] * share / 1.5, p[2] / 2, p[3] * share / 0.8, p[4] / 0.27, p[5], *[2 * q for q in p[6:7]], *more]
    )


def names(M):
    r = [f'轴{k + 1}' for k in range(M.n - len(M.tags))] + M.tags
    if M.role is not None:
        f = ['左右翼', '同一侧', '离敌军主力', '敌军被缠住', '缠住时离战场', '绕哪边', '绕路']
        f = [*f, '人手已够', '人手已够×优势', '离别队远', '离别队远×优势', '进攻×优势', '慢队进攻', '快队进攻', '气垫队进攻'][
            : M.facts
        ]
        r += [f'分工{k + 1}' for k in range(M.role.shape[1])] + [f + '（甲）' for f in f] + [f + '（乙）' for f in f]
        r += ['慢队分工', '快队分工', '悬浮队分工']
    return (
        r
        + [g[0] for g in M.genes_]
        + M.yes
        + (['边打边攒', '多爱敌后', '厂闲还造', '造到得了的兵'][: 2 + M.spare] if M.fund else [])
        + ['离敌近', '偏哪边', '离工人远', '危险', '有兵', '有塔', '有家当', '部队去处', '近敌矿', '刚丢过', '老地方'][: M.sites]
    )


def shares(cuts):
    """一局里先后用的几种打法各占多大分量：前 4 分钟占六成，4 到 10 分钟三成半，以后半成（海选数据里偏好的影响大致这样分）"""
    at = lambda t: float(np.interp(t, [0, 240, 600, 1500], [0, 0.6, 0.95, 1]))
    e = [0.0, *map(at, cuts), 1.0]
    return np.diff(e)


def lift(M, z, old):
    """旧地图的点 → 新地图的点"""
    if old.dim == M.dim:
        return z
    r = M.zero()
    for k in range(old.where):  # 前面几段一一对应；新事实多出来的几样当作没有
        n = old.at[k + 1] - old.at[k]
        r[M.at[k] : M.at[k] + n] = z[old.at[k] : old.at[k + 1]]
    for (g, _, step), v in zip(old.genes_, old.part(z, old.where)):
        k = [q[0] for q in M.genes_].index(g)
        r[M.at[M.where] + k] = v * step / M.genes_[k][2]
    if old.yes:
        r[M.at[M.where + 1] : M.at[M.where + 1] + len(old.yes)] = old.part(z, old.where + 1)
    if old.fund:
        k = old.part(z, old.where + 2)
        r[M.at[M.where + 2] : M.at[M.where + 2] + len(k)] = k
    if old.sites:
        k = old.part(z, old.where + 3)
        r[M.at[M.where + 3] : M.at[M.where + 3] + len(k)] = k
    return r


def exams(M, panels):
    """考官团的局也用上（“目录:打法册:册子用的地图”）：册子里的一个点对某个考官。考官有多强，另外单独估"""
    for q in panels:
        d, book, src = q.split(':')
        old, B = atlas.Map(src), np.load(book)
        for l in open(d + '/对局.jsonl'):
            if l.endswith('\n'):
                r = json.loads(l)
                w, foe, m, _, t = r['key']
                if w != '她' and f'{w}|{m}|{t}' not in B.files and w not in B.files:
                    continue
                z = old.zero() if w == '她' else B[f'{w}|{m}|{t}' if f'{w}|{m}|{t}' in B.files else w]
                yield m, t, lift(M, z, old), foe, r['score']


def load(outs, src=None, panels=()):
    """几张地图的局合在一起（以最后一张为准，旧地图的点换算过来）；src：再加上以前的海选（对手是原来的她）。
    返回 地图、图名、两边起作用的量、谁赢、别的原因（添乱的部分差多少、是哪个考官）、原始记录"""
    M, rows, m, A, B, y, junk, foes, met = atlas.Map(outs[-1]), [], [], [], [], [], [], [], []
    for out in outs:
        old = atlas.Map(out)
        for l in open(out + '/对局.jsonl'):
            if l.endswith('\n'):
                q = json.loads(l)
                if 'foe' in q:  # 对手是考官的局
                    met.append((q['map'], q['seat'], lift(M, np.array(q['z']), old), q['foe'], q['score']))
                    continue
                p = q['z'] if 'cuts' in q else [[z] for z in q['z']]
                q['plans'] = [[lift(M, np.array(z), old) for z in v] for v in p]
                for v in q['plans']:  # 中途换打法时只换性子；手写的数字、分工几成、要不要，整局都是第一种的
                    for z in v[1:]:
                        k = slice(M.at[M.where if M.role is None else 4], M.at[M.where + 2] + 1 if M.fund else M.dim)
                        z[k] = v[0][k]
                q['part'] = [shares(c) if 'cuts' in q else [1.0] for c in q.get('cuts', [0, 0])]
                q['z'] = [v[0] if len(v) == 1 or p[t][0] == p[t][1] else None for t, v in enumerate(q['plans'])]  # None：中途换过
                rows.append(q)
    side = [[], []]
    for t in (0, 1):  # 中途换过打法的局：几种打法起作用的量按分量加起来
        n = [len(q['plans'][t]) for q in rows]
        e = effect(M, [z for q in rows for z in q['plans'][t]]) * np.concatenate([q['part'][t] for q in rows])[:, None]
        side[t] = np.add.reduceat(e, np.cumsum([0, *n[:-1]]))
    for q in rows:
        m.append(q['map'])
        y.append(q['win'])
        junk.append(0)
    if src:
        W = np.load(src + '/性子.npz')['W'].astype(float)
        P, L = np.array([M.back(w) for w in W]), np.linalg.norm(W / M.sd, axis=1)
        J = np.maximum(L**2 - (P[:, : M.n] ** 2).sum(1), 0)
        for g in atlas.games(src):
            w, q, _, t = g['key']
            z = (P[w], M.zero())
            m.append(q)
            A.append(z[t])
            B.append(z[1 - t])
            y.append(g['score'] if t == 0 else 1 - g['score'])
            junk.append(J[w] * (1 if t == 0 else -1))
    for q, t, z, foe, score in [*met, *exams(M, panels)]:
        z = (z, M.zero())
        m.append(q)
        A.append(z[t])
        B.append(z[1 - t])
        y.append(score if t == 0 else 1 - score)
        junk.append(0)
        foes.append((foe, -1 if t == 0 else 1))
    a, b = (np.vstack([side[t], effect(M, v)]) if v else side[t] for t, v in ((0, A), (1, B)))
    who = sorted({f for f, _ in foes})
    other = np.zeros((len(y), 1 + len(who)))
    other[:, 0] = np.array(junk) / 100
    for i, (f, v) in enumerate(foes, len(y) - len(foes)):
        other[i, 1 + who.index(f)] = v
    return M, np.array(m), a, b, np.array(y), other, rows


def blocks(M, m, a, b, other, maps):
    I, J = np.triu_indices(M.n, 1)
    D = (m[:, None] == np.array(maps)[None]).astype(float)
    each = lambda v: (D[:, :, None] * v[:, None]).reshape(len(a), -1)
    return {
        '图': np.c_[D, other],
        '强弱': a - b,
        '走多远': np.hstack([a**2 - b**2, a[:, I] * a[:, J] - b[:, I] * b[:, J]]),
        '看图': each(a - b),
        '看座位': each(a + b),  # 同一张图，坐 0 号位和 1 号位各偏爱什么
        '相克': a[:, I] * b[:, J] - a[:, J] * b[:, I],
    }


def solve(X, y, lam, steps=12, wt=1.0):
    """逻辑回归，每列有自己的收缩力度；wt：每局算多少分量。返回权重和它的不确定程度"""
    w = np.zeros(X.shape[1])
    for _ in range(steps):
        p = 1 / (1 + np.exp(-X @ w))
        s = np.maximum(p * (1 - p), 1e-4) * wt
        H = (X * s[:, None]).T @ X + np.diag(lam)
        step = np.linalg.solve(H, X.T @ ((y - p) * wt) - lam * w)
        w += step
        if np.abs(step).max() < 1e-4:
            break
    return w, H


GRID = {
    '图': [1.0],
    '强弱': [10, 30, 100, 300],
    '走多远': [300, 1000, 3000, 10000],
    '看图': [300, 1000, 3000, 10000],
    '看座位': [300, 1000, 3000, 10000],
    '相克': [300, 1000, 3000, 10000],
}


def cross(F, y, use, lam, fold, k=4):
    """没学过的局上，每局猜错多少"""
    X, L = np.hstack([F[q] for q in use]), np.concatenate([np.full(F[q].shape[1], float(lam[q])) for q in use])
    out = np.zeros(len(y))
    for j in range(k):
        te = fold == j
        z = X[te] @ solve(X[~te], y[~te], L, 6)[0]
        out[te] = np.logaddexp(0, z) - y[te] * z
    return out


def fit(out, src=None, more=(), panels=()):
    """more：以前的地图目录，局数合起来用；panels：考官团的局也用上"""
    t0, L = time.time(), []
    say = lambda x: (print(x, flush=True), L.append(x))
    M, m, a, b, y, other, R = load([*more, out], src, panels)
    maps, new, fold = sorted(set(m)), len(R), rng.integers(0, 4, len(y))
    F = blocks(M, m, a, b, other, maps)
    say(f'{new} 局地图上的，{len(y) - new} 局别处的')
    lam, use, val = {q: v[0] for q, v in GRID.items()}, ['图'], np.arange(len(y)) < new  # 只在地图的局上算准不准
    base = cross(F, y, use, lam, fold)
    say(f'只知道是哪张图：每局误差 {base[val].mean():.4f}')
    for q in GRID:
        if q == '图':
            continue
        E = {v: cross(F, y, use + [q], {**lam, q: v}, fold) for v in GRID[q]}
        lam[q] = min(E, key=lambda v: E[v][val].mean())
        d = (base - E[lam[q]])[val]
        t = d.mean() / (d.std() / len(d) ** 0.5)
        say(
            f'加上“{q}”（收缩 {lam[q]}）：误差 {E[lam[q]][val].mean():.4f}，少了 {1e3 * d.mean():.2f}/千（t = {t:.1f}）{"  ← 真的" if t > 2 else ""}'
        )
        if t > 0.5:
            use, base = use + [q], E[lam[q]]
    X, lams = np.hstack([F[q] for q in use]), np.concatenate([np.full(F[q].shape[1], float(lam[q])) for q in use])
    w, H = solve(X, y, lams)
    np.savez(out + '/地图.npz', maps=maps, use=use, w=w, H=H, sizes=[F[q].shape[1] for q in use])
    C = Chart(out)
    g, sd = C.W['强弱'], C.sd['强弱']
    o = np.argsort(-np.abs(g / sd))[:12]
    say('最说得准的偏好：' + '，'.join(f'{names(M)[k]} {g[k]:+.2f}（t {g[k] / sd[k]:+.1f}）' for k in o))
    say(f'{time.time() - t0:.0f} 秒')
    with open(out + '/地图.txt', 'a') as f:
        f.write('\n'.join(L) + '\n\n')
    return C


class Chart:
    """画好的地图。luck：给一个随机数发生器，就从“所有说得通的地图”里随机拿一张（拿不准的地方每次不一样）"""

    def __init__(s, out, luck=None):
        q = np.load(out + '/地图.npz')
        s.M, s.maps, w = atlas.Map(out), [str(v) for v in q['maps']], q['w']
        if luck is not None:
            w = w + np.linalg.solve(np.linalg.cholesky(q['H']).T, luck.normal(size=len(w)))
        at = np.cumsum([0, *q['sizes']])
        s.W = {str(k): w[at[i] : at[i + 1]] for i, k in enumerate(q['use'])}
        if luck is None:
            v = np.sqrt(np.diag(np.linalg.inv(q['H'])))
            s.sd = {str(k): v[at[i] : at[i + 1]] for i, k in enumerate(q['use'])}
        s.size, s.H, s.root = {str(k): int(n) for k, n in zip(q['use'], q['sizes'])}, q['H'], None

    def worth(s, Z, k=None, seat=None):
        """比原来的她强多少（对数几率）。k：第几张图，None = 九张平均；seat：坐 0 号还是 1 号位"""
        e, n = effect(s.M, Z), s.M.n
        v = e @ s.W['强弱'] if '强弱' in s.W else np.zeros(len(e))
        if '走多远' in s.W:
            I, J = np.triu_indices(n, 1)
            v = v + np.hstack([e**2, e[:, I] * e[:, J]]) @ s.W['走多远']
        if '看图' in s.W:
            H = s.W['看图'].reshape(len(s.maps), -1)
            v = v + e @ (H.mean(0) if k is None else H[k])
        if '看座位' in s.W and k is not None and seat is not None:
            v = v + e @ s.W['看座位'].reshape(len(s.maps), -1)[k] * (1 if seat == 0 else -1)
        return v

    def unsure(s, Z, base, k=None, seat=None):
        """“这几个点比 base 强多少”拿不准的程度（一倍误差）"""
        if s.root is None:
            s.root = np.linalg.inv(np.linalg.cholesky(s.H))
        e, n, maps = effect(s.M, np.vstack([Z, base])), s.M.n, len(s.maps)
        I, J = np.triu_indices(n, 1)
        d = np.full(maps, 1 / maps) if k is None else np.eye(maps)[k]
        each = (d[None, :, None] * e[:, None]).reshape(len(e), -1)
        X = []
        for q, size in s.size.items():
            x = {'强弱': lambda: e, '走多远': lambda: np.hstack([e**2, e[:, I] * e[:, J]]), '看图': lambda: each}
            if k is not None and seat is not None:
                x['看座位'] = lambda: each * (1 if seat == 0 else -1)
            X.append(x[q]() if q in x else np.zeros((len(e), size)))
        X = np.hstack(X)
        return np.linalg.norm((X[:-1] - X[-1]) @ s.root.T, axis=1)

    def best(s, far, k=None, seat=None, tries=6, steps=250, seed=0, avoid=(), gap=0.0, center=None, doubt=0.0, start=None):
        """离 center（默认原来的她）不超过 far 的地方里最强的一点。doubt：把拿不准的程度扣掉几倍，免得挑到只是运气好的地方。start：第一次从这里找起。
        avoid、gap：主轴上离这些点至少多远，用来找“同样强但不一样”的打法"""
        M, r, top = s.M, np.random.default_rng(seed), (-9e9, None)
        size = np.r_[np.full(M.n, 3.3), np.ones(M.dim - M.n)]
        yes = slice(M.at[M.where + 1], M.at[M.where + 2]) if M.yes else None
        base = M.zero() if center is None else np.asarray(center, float)
        mid = base[: M.n]
        good = lambda Z: s.worth(Z, k, seat) - (doubt * s.unsure(Z, base, k, seat) if doubt else 0)
        if M.role is not None:
            size[M.at[1] : M.at[4]], size[M.at[4] : M.at[5]] = 3, 0.2

        def inside(z):
            for q in avoid:
                d = z[: M.n] - q[: M.n]
                l = np.linalg.norm(d) + 1e-9
                if l < gap:
                    z[: M.n] = q[: M.n] + d * gap / l
            z[: M.n] = mid + (z[: M.n] - mid) * min(1, far / (np.linalg.norm(z[: M.n] - mid) + 1e-9))
            if M.role is not None:
                z[M.at[1] : M.at[2]] *= min(1, 0.8 * far / (np.linalg.norm(z[M.at[1] : M.at[2]]) + 1e-9))
                z[M.at[2] : M.at[4]] = np.clip(z[M.at[2] : M.at[4]], -4, 4)
                z[M.at[4] : M.at[5]] = np.clip(z[M.at[4] : M.at[5]], 0, 0.8)
            z[M.at[M.where] : M.at[M.where + 1]] = np.clip(z[M.at[M.where] : M.at[M.where + 1]], -1.5, 1.5)
            if M.yes:
                z[yes] = np.clip(z[yes], 0, 1)
            if M.fund:
                k = M.at[M.where + 2]
                z[k] = np.clip(z[k], 0, M.fund)
                z[k + 1 :] = np.clip(z[k + 1 :], -3, 3)
            return M.fix(z) if M.still else z

        E = np.eye(M.dim) * 1e-2
        for k_ in range(tries):
            z = inside(np.array(start, float) if start is not None and k_ == 0 else base + r.normal(size=M.dim) * size)
            for i in range(steps):
                g = (good(z + E) - good(z - E)) / 2e-2 * size
                z = inside(
                    z + g / (np.linalg.norm(g) + 1e-9) * size * (0.4 if start is not None and k_ == 0 else 1.2) * (1 - i / steps)
                )
            if M.yes:
                z[yes] = z[yes] > 0.5
            v = good(z[None])[0]
            if v > top[0]:
                top = v, z.copy()
        return top


def habits(outs):
    """打法 → 行为：每个方向让她多做什么、少做什么（每局的波动为 1）。只看从头到尾一种打法的局"""
    M, *_, R = load(outs)
    R, dim = [r for r in R if r['z'][0] is not None and r['z'][1] is not None], M.dim
    Z, n = np.array([z for r in R for z in r['z']]), max(len(q) for r in R[:50] for q in r['me'] if q)
    Y = np.array([(r['me'][t] or [np.nan] * n) + (r['go'][t] or [np.nan] * 43) for r in R for t in (0, 1)], float)
    where = collections.defaultdict(list)
    for i, q in enumerate((r['map'], t) for r in R for t in (0, 1)):
        where[q].append(i)
    B = np.zeros((dim, Y.shape[1]))
    for k in range(Y.shape[1]):
        v, ok = Y[:, k].copy(), ~np.isnan(Y[:, k])
        for i in where.values():
            v[i] -= np.nanmean(v[i]) if ok[i].any() else 0
        v /= v[ok].std() + 1e-9
        B[:, k] = np.linalg.solve(Z[ok].T @ Z[ok] + 50 * np.eye(dim), Z[ok].T @ v[ok])
    return B


def tell(v, n=6):
    """一串行为变化说成人话"""
    r = [f'{t // 60} 分{whims.NAMES[c]}' for t in whims.LOOK for c in range((len(v) - 43) // 3)]
    r += [f'{t}{g}' for t in ('开局', '中期', '后期') for g in whims.GO] + ['第一次过半场']
    return '，'.join(f'{r[k]}{v[k]:+.1f}' for k in np.argsort(-np.abs(v))[:n])
