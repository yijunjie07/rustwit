#!/usr/bin/env python3
"""战略地图：整局的打法是一个点，看哪里强、在哪种地图上强、谁克谁、有多少种一样好的打法。
打法不起名字、不由人写：从两万局随机性子里，自动找出“真正会改变行为”的那些方向（轴），只在这些方向上大胆试。
（不改变行为的方向只会添乱，让她变弱。改变行为的方向：离原来 8 以内几乎没有代价；再远，随便走平均会变弱，要挑对方向。）
bench/atlas.py axes 目录 --src 海选目录                    找轴，存成 目录/轴.npz
bench/atlas.py widen 目录 --old 旧目录 --src 海选目录       第二张地图：再加小队分工、新事实和几个手写的数字
bench/atlas.py grow 目录 --old 旧目录 --src 海选目录         下一张地图：轴接着用，再加上后来写的新能力和只管 10 分钟以后的轴
bench/atlas.py play 目录 --games 9000 --cloud inf          双方各随机抽一种打法对打，逐局存；断了用同一条命令接着打
    --switch 0.6：六成的局中途换两次打法，时间随机；每局都另存那两个时刻双方的处境：用来学“什么局面该换成什么打法”
    --center 点.npz：不从原来的她出发，从这个点出发试
    --foes 考官,考官 --share 0.35：三成半的局，对手换成考官团里的（免得只会打自己人）
bench/atlas.py fit 目录                                    画地图，并在没用过的局上检验；存 目录/地图.npz
要用冻结的程序：RW_BUILD=…/build"""

import argparse, fcntl, json, os, sys, threading, time

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np

import arena, cloud, foster, general, records

BLOCKS = [(0, 41), (41, 123), (123, 161), (161, 237)]  # 买兵开局、买兵以后、指挥开局、指挥以后
# 手写的数字也交给她试（倍数的对数，最后一项是一格多大）：飞机攒多少才出门、敢冒多大险
GENES = [('wing', 2400, 0.8), ('wingRisk', 0.45, 0.6)]
# 第二张地图再加：攒钱的耐心、能看多远的大件、分几路小队、船攒多少才出门
MORE_GENES = [('wing', 2400, 1.0), ('wingRisk', 0.45, 0.7), ('patience', 12, 1.0), ('reach', 120, 0.7)]
MORE_GENES += [('squads', 5, 0.7), ('fleet', 2600, 0.8)]
YES = ['flank', 'forward']  # 第三张地图再加：能不能绕左右翼、从离敌人最近的工厂出兵；只有要和不要
YES4, FUND = [*YES, 'hidden'], 0.6  # 第四张再加：能不能在敌后建造，和边打边攒最多存几成收入
# 大筛查：以前没人怀疑过的写死的数字，一次全试。买兵和指挥的随机度、命令坚持几秒、多久问一个小队、离队多远算掉队、多远能入队、
# 几个人一起盖、多远去帮忙、多危险才逃、放弃一个地点几秒、建筑离家和离前线多远、微操从多远接手
SCREEN = [('heat', 0.3, 0.7), ('calm', 0.3, 0.7), ('hold', 8, 0.8), ('ask', 60, 0.8), ('leash', 700, 0.5), ('joinFar', 400, 0.6)]
SCREEN += [('help', 2, 0.8), ('helpFar', 350, 0.8), ('flee', 1, 1.0), ('ban', 15, 1.0), ('homeFar', 450, 0.5)]
SCREEN += [('frontFar', 260, 0.6), ('grab', 360, 0.4)]
SITE = 11  # 前线的炮塔和工厂造在哪：对一个地点的 11 样事实各有多看重（Buyer.P）；最后一样是“老地方”（离敌人最近的自家建筑旁）
SPLIT = ['splitSlow', 'splitFast', 'splitHover']  # 慢的、快的、悬浮的小队，各有几成听第二套性子
FACT = 2.5  # 只有性子看得见的事实（General.MORE；第二张地图 5 样，第三张加“绕哪边、绕不绕”是 7 样）；它们的波动大约 0.4，乘 2.5 就和别的特征一样有分量


def games(src):
    """海选到决赛的全部对局：谁、得分、图和出生点、造什么、怎么走"""
    G = []
    for f in ('海选', '海选补', '复赛', '决赛'):
        for l in open(f'{src}/{f}.jsonl'):
            r = json.loads(l)
            if not r['error'] and isinstance(r['key'][0], int) and r.get('me'):
                G.append(r)
    return G


def ways(G, X, Y):
    """哪些方向真正改变行为。X：每个性子（标准化以后），Y：每局的行为。返回按影响大小排好的方向"""
    who = np.array([g['key'][0] for g in G])
    spots = sorted({(g['key'][1], g['key'][3]) for g in G})
    D = np.eye(len(spots))[[spots.index((g['key'][1], g['key'][3])) for g in G]]
    M = np.zeros((len(X), Y.shape[1]))  # 每个性子的平均行为，减去地图和出生点的影响，以一局的波动为 1
    for k in range(Y.shape[1]):
        ok = ~np.isnan(Y[:, k])
        v = Y[ok, k] - D[ok] @ np.linalg.lstsq(D[ok], Y[ok, k], rcond=None)[0]
        M[:, k] = np.bincount(who[ok], v / (v.std() + 1e-9), len(X)) / np.maximum(np.bincount(who[ok], minlength=len(X)), 1)
    w = np.bincount(who, minlength=len(X)).astype(float)[:, None] ** 0.5
    K = X * w
    return np.linalg.svd(np.linalg.solve(K.T @ K + 1e4 * np.eye(X.shape[1]), K.T @ (M * w)), full_matrices=False)[:2]


def axes(out, src, n=20):
    W = np.load(src + '/性子.npz')['W'].astype(float)
    G, sd = games(src), W.std(0) + 1e-9
    X, who, y = W / sd, np.array([g['key'][0] for g in G]), np.array([g['score'] for g in G])
    U, s = ways(G, X, np.array([g['me'] + (g.get('go') or [np.nan] * 43) for g in G], float))
    # 另加 4 条：两万局里算出来“更容易赢”的方向，分成四块
    N = np.bincount(who, minlength=len(W)).astype(float)
    i, r, w = np.where(N > 0)[0], np.linalg.norm(X, axis=1), N**0.5
    m = np.bincount(who, y, len(W))[i] / N[i]
    B = np.c_[np.ones(len(i)), r[i], r[i] ** 2] * w[i, None]
    rest = m * w[i] - B @ np.linalg.lstsq(B, m * w[i], rcond=None)[0]
    K = X[i] * w[i, None]
    c = np.linalg.solve(K.T @ K + 1e4 * np.eye(len(sd)), K.T @ rest)
    C = np.zeros((len(sd), len(BLOCKS)))
    for j, (a, b) in enumerate(BLOCKS):
        C[a:b, j] = c[a:b] / np.linalg.norm(c[a:b])
    Q = np.linalg.qr(np.hstack([C, U[:, :n]]))[0]
    Q *= np.sign((Q * np.hstack([C, U[:, :n]])).sum(0))
    os.makedirs(out, exist_ok=True)
    np.savez(out + '/轴.npz', axes=Q, sd=sd, good=c, first=len(BLOCKS))
    print(
        f'{len(G)} 局，{len(i)} 个性子 → {Q.shape[1]} 条轴；前 {n} 个行为方向占行为变化的 {100 * (s[:n] ** 2).sum() / (s**2).sum():.0f}%'
    )


def widen(out, old, src, n=12, screen=False, extra=None):
    """第二张地图：主轴和旧的一样，再加分工的轴（指挥那一半性子里，真正改变走法的方向）"""
    q, G = np.load(old + '/轴.npz'), [g for g in games(src) if g.get('go')]
    X = np.load(src + '/性子.npz')['W'].astype(float) / q['sd']
    U, s = ways(G, X[:, 123:], np.array([g['go'] for g in G], float))
    Q = q['axes']
    if extra:  # 别的办法算出来的好方向（标准化单位）：去掉现有的轴已经能表达的部分，剩下的当新轴
        for v in np.load(extra)['dirs']:
            v = v - Q @ (Q.T @ v)
            Q = np.c_[Q, v / np.linalg.norm(v)]
    os.makedirs(out, exist_ok=True)
    wide = [(g, b, 1.6 if g == 'patience' else s_) for g, b, s_ in MORE_GENES]  # 攒钱的耐心最多试到一分钟左右
    wide += SCREEN if screen else []
    step = dict(gene=[g[0] for g in wide], base=[g[1] for g in wide], step=[g[2] for g in wide])
    np.savez(
        out + '/轴.npz',
        **{k: q[k] for k in q.files if k not in ('role', 'facts', 'yes', 'axes')},
        axes=Q,
        role=U[:, :n],
        facts=7,
        yes=YES4,
        fund=FUND,
        **step,
    )
    print(f'分工的轴 {n} 条，占走法变化的 {100 * (s[:n] ** 2).sum() / (s**2).sum():.0f}%；一共 {Map(out).dim} 个数')


def kinds(out, old):
    """给大图用的地图：再加三条轴，整局多爱飞机、多爱船、多爱悬浮；以前的轴是从 9 张小图上找的，几乎不会碰这些"""
    q = np.load(old + '/轴.npz')
    Q = q['axes']
    for facts in ((20, 10), (21, 11), (22,)):  # Buyer.facts 里的第几样：会飞的和空军厂、船和船厂、悬浮的
        v = np.zeros(len(Q))
        for p in range(3):
            v[[41 * p + f for f in facts]] = 1
        v -= Q @ (Q.T @ v)
        Q = np.c_[Q, v / np.linalg.norm(v)]
    more = {k: q[k] for k in q.files if k not in ('axes', 'yes', 'sites')}
    more['yes'] = [str(v) for v in q['yes']] + [v for v in ('one', 'duel') if v not in q['yes']]
    os.makedirs(out, exist_ok=True)
    np.savez(out + '/轴.npz', axes=Q, sites=SITE, **more)
    print(f'{Q.shape[1]} 条主轴，一共 {Map(out).dim} 个数')


def reach(out, old):
    """再加几样朴素事实：买兵时“这种兵到得了敌人家吗”，指挥时“是慢队、快队还是气垫队在进攻”；空军没目标时去敌人老家看看（要不要）"""
    q = np.load(old + '/轴.npz')
    os.makedirs(out, exist_ok=True)
    more = {k: q[k] for k in q.files if k not in ('facts', 'spare', 'yes')}
    np.savez(out + '/轴.npz', facts=15, spare=2, yes=[*map(str, q['yes']), 'seek'], **more)
    print(f'一共 {Map(out).dim} 个数')


GOES = '回家 我的矿 空矿 敌矿 敌老家 敌建筑 敌工厂 敌工人 敌军 会合 不动'.split()


def late(out, old):
    """再加几条只管 10 分钟以后的轴，各是一样朴素事实。买兵：不能打仗的运输船、工程兵、打得到已知敌人的、只有它打得到的、打它的火力有多少；
    指挥：各种去处多爱去一点。以前赛场的规则是“一个单位都不剩”，还常常提前判赢，收尾那几分钟从没好好练过"""
    q = np.load(old + '/轴.npz')
    Q = q['axes']
    tags = [*(q['tags'] if 'tags' in q.files else ['多造飞机', '多造船', '多造气垫'])]
    buy = (19, '爱运输船'), (17, '爱工程兵'), (38, '造打得到的'), (39, '造只有它打得到的'), (40, '造怕挨打的')
    for f, name in [(82 + f, n) for f, n in buy] + [(123 + 76 + k, '爱去' + n) for k, n in enumerate(GOES)]:
        v = np.zeros(len(Q))
        v[f] = 1
        v -= Q @ (Q.T @ v)
        Q = np.c_[Q, v / np.linalg.norm(v)]
        tags.append('后期' + name)
    os.makedirs(out, exist_ok=True)
    np.savez(out + '/轴.npz', axes=Q, tags=tags, **{k: q[k] for k in q.files if k not in ('axes', 'tags')})
    print(f'{Q.shape[1]} 条主轴，一共 {Map(out).dim} 个数')


def grow(out, old, src, n=8):
    """下一张地图。新的轴只管 10 分钟以后：以前的轴都是整局一起动的，而多数局到不了那么晚，后期的偏好几乎没练过"""
    q, G = np.load(old + '/轴.npz'), [g for g in games(src) if g.get('go')]
    X, Q, k = np.load(src + '/性子.npz')['W'].astype(float) / q['sd'], q['axes'], len(G[0]['me']) // 3
    Y = np.array([g['me'][2 * k :] + g['go'][28:42] for g in G], float)
    for a, b in ((82, 123), (199, 237)):  # 买兵、指挥
        U, s = ways(G, X[:, a:b], Y)
        for u in U.T[: n // 2]:
            v = np.zeros(len(Q))
            v[a:b] = u
            v -= Q @ (Q.T @ v)
            Q = np.c_[Q, v / np.linalg.norm(v)]
    os.makedirs(out, exist_ok=True)
    gene, rest = [str(g) for g in q['gene']], np.zeros(len(q['gene']))
    more = {k: q[k] for k in q.files if k not in ('axes', 'gene', 'base', 'step', 'facts', 'rest', 'still', 'spare')}
    if 'enough' not in gene:
        gene, rest = [*gene, 'enough'], np.r_[rest, 1.5]
        more.update(base=np.r_[q['base'], 3.0], step=np.r_[q['step'], 1.3])
    else:
        more.update(base=q['base'], step=q['step'], rest=q['rest'])
    more = {'rest': rest, **more}
    more['yes'] = [str(v) for v in q['yes']] + [v for v in ('keep', 'ahead') if v not in q['yes']]
    np.savez(out + '/轴.npz', axes=Q, gene=gene, facts=12, spare=1, still=['flank', 'hidden', 'forward', 'fund'], **more)
    print(f'{Q.shape[1]} 条主轴，一共 {Map(out).dim} 个数')


class Map:
    """打法（一个点 z）↔ 游戏里的性子。z 依次是：
    主轴 | 分工（第二套性子和第一套差在哪）| 第一套看新事实 | 第二套看新事实 | 各种小队分出几成 | 手写的数字 | 要不要 | 存几成、多爱敌后
    第一张地图只有主轴和手写的数字，第二张到手写的数字为止，第三张到“要不要”为止"""

    def __init__(s, out):
        q = np.load(out + '/轴.npz')
        s.Q, s.sd, s.role = q['axes'], q['sd'], q['role'] if 'role' in q.files else None
        s.n, s.genes_ = s.Q.shape[1], MORE_GENES if s.role is not None else GENES
        if 'gene' in q.files:
            s.genes_ = [(str(g), float(b), float(t)) for g, b, t in zip(q['gene'], q['base'], q['step'])]
        s.facts, s.yes = int(q['facts']) if 'facts' in q.files else 5, [str(v) for v in q['yes']] if 'yes' in q.files else []
        s.fund = float(q['fund']) if 'fund' in q.files else 0
        s.spare = int(q['spare']) if 'spare' in q.files else 0  # 买兵另加几样事实：同类工厂闲着几成、这种兵到得了敌人家吗
        s.rest = q['rest'] if 'rest' in q.files else np.zeros(len(s.genes_))  # 原来的她在哪：enough 原来是关着的
        s.sites = int(q['sites']) if 'sites' in q.files else 0
        s.tags = [str(v) for v in q['tags']] if 'tags' in q.files else []  # 最后几条主轴的名字
        s.still = [str(v) for v in q['still']] if 'still' in q.files else []  # 证明过有害或没用，不再试
        more = [] if s.role is None else [s.role.shape[1], s.facts, s.facts, len(SPLIT)]
        s.at = np.cumsum(
            [
                0,
                s.n,
                *more,
                len(s.genes_),
                *([len(s.yes)] if s.yes else []),
                *([2 + s.spare] if s.fund else []),
                *([s.sites] if s.sites else []),
            ]
        )
        s.where = len(more) + 1  # 手写的数字是第几段
        s.dim = int(s.at[-1])

    def zero(s):
        """原来的她"""
        z = np.zeros(s.dim)
        z[s.at[s.where] : s.at[s.where + 1]] = s.rest
        if s.sites:
            z[-1] = 9  # 永远在老地方
        return z

    def site(s, z):
        return np.round(2 * s.part(z, -1), 2)

    def part(s, z, k):
        k %= len(s.at) - 1
        return np.asarray(z, float)[s.at[k] : s.at[k + 1]]

    def whim(s, z):
        return np.round((s.Q @ s.part(z, 0)) * s.sd, 2)

    def genes(s, z):
        r = [
            f'{g}={0 if o and v >= o else base * 2 ** (step * v):.4g}'
            for (g, base, step), v, o in zip(s.genes_, s.part(z, s.where), s.rest)
        ]
        r += [f'{g}={v:.2f}' for g, v in zip(SPLIT, s.part(z, 4))] if s.role is not None else []
        r += [f'{g}={v:.0f}' for g, v in zip(s.yes, s.part(z, s.where + 1))] if s.yes else []
        return ','.join(r + ([f'fund={s.part(z, s.where + 2)[0]:.2f}'] if s.fund else []))

    def back(s, w):
        """性子 → 最近的点（其余都当作没改）"""
        return np.r_[s.Q.T @ (np.asarray(w, float) / s.sd), np.zeros(s.dim - s.n)]

    def fix(s, z):
        """从别的点出发试的时候，有些数不能超出范围：小队分出几成、要不要、存几成"""
        if s.role is not None:
            z[s.at[4] : s.at[5]] = np.clip(z[s.at[4] : s.at[5]], 0, 0.9)
        if s.yes:
            z[s.at[s.where + 1] : s.at[s.where + 2]] = np.clip(z[s.at[s.where + 1] : s.at[s.where + 2]], 0, 1)
        if s.fund:
            k = s.at[s.where + 2]
            z[k] = np.clip(z[k], 0, s.fund)
        for g in s.still:
            z[s.at[s.where + 2] if g == 'fund' else s.at[s.where + 1] + s.yes.index(g)] = 0
        return z

    def options(s, t, plans, cuts=()):
        """第 t 边先后用几种打法 → 游戏参数。性子本来分三段（4 分钟、10 分钟换段），和换打法的时间合在一起切开"""
        edge, buy, go, go2 = sorted({240, 600, *cuts}), [], [], []
        V = [s.whim(z) for z in plans]
        for a in [0, *edge]:
            k, p = sum(a >= c for c in cuts), (a >= 240) + (a >= 600)
            buy += [*V[k][41 * p : 41 * (p + 1)], *(FACT * s.part(plans[k], s.where + 2)[1:] if s.fund else [])]
            u = V[k][123 + 38 * p : 123 + 38 * (p + 1)]
            if s.role is None:
                go += list(u)
                continue
            d = (s.role @ s.part(plans[k], 1) * s.sd[123:])[38 * p : 38 * (p + 1)]
            go += [*u, *(FACT * s.part(plans[k], 2))]
            go2 += [*(u + d), *(FACT * s.part(plans[k], 3))]
        f = lambda v: ','.join(f'{q:.4g}' for q in v)
        r = [f'-Drwbrain.cuts.{t}=' + ','.join(map(str, edge)), f'-Drwbrain.whim.{t}={f(buy)}', f'-Drwbrain.urge.{t}={f(go)}']
        if s.sites and s.part(plans[0], -1)[-1] < 6:
            r.append(f'-Drwbrain.site.{t}={f(s.site(plans[0]))}')
        return r + ([f'-Drwbrain.urge2.{t}={f(go2)}'] if go2 else [])


def draw(r, M, far):
    """一种随机的打法：方向随便，走多远也随便；一成是原来的她"""
    if r.random() < 0.1:
        return np.zeros(M.dim)  # 出发点本身
    z = r.normal(size=M.dim)

    def ball(a, b, far):
        z[a:b] *= far * r.random() ** 0.5 / np.linalg.norm(z[a:b])

    ball(0, M.n, far)
    if M.role is not None:
        ball(M.at[1], M.at[2], 0.8 * far)
        z[M.at[2] : M.at[4]] *= 2
        z[M.at[4] : M.at[5]] = r.uniform(0, 0.8, len(SPLIT)) * (r.random() < 0.75)  # 四分之一的局不分工
    if M.yes:
        z[M.at[M.where + 1] : M.at[M.where + 2]] = r.random(len(M.yes)) < 0.5
    if M.fund:
        k = M.at[M.where + 2]
        z[k] = r.uniform(0, M.fund) * (r.random() < 0.6)
        z[k + 1 : k + 2 + M.spare] *= 1.5
    return np.round(z, 2)


def switching(r):
    """一局里什么时候换打法（秒）：第一次 1.5 到 8 分钟，第二次再过 1.5 到 6 分钟"""
    a = int(r.integers(90, 481))
    return [a, a + int(r.integers(90, 361))]


def job(M, m, seed, plans, cuts=((), ()), brain=None):
    """一局：双方各自先后用的打法；随机度和考试一样"""
    sides = [(brain or general.BRAIN, None, M.genes(plans[t][0])) for t in (0, 1)]
    return m, seed, sides, 0.3, (0, 0), M.options(0, plans[0], cuts[0]) + M.options(1, plans[1], cuts[1])


def scene(mine, theirs, cuts):
    """换打法那一刻的处境（records 里每 30 秒一行）：[她自己知道的，对手自己知道的]。后一半只给裁判用，她看不到。
    那时已经打完了就是 None"""
    r = []
    for c in cuts:
        i = [int(np.searchsorted(X[:, 0], c, side='right')) - 1 for X in (mine, theirs)]
        ok = min(i) >= 0 and min(mine[-1, 0], theirs[-1, 0]) >= c - 30
        r.append([[round(float(v), 2) for v in X[k][records.H :]] for X, k in zip((mine, theirs), i)] if ok else None)
    return r


def lock(out):
    f = open(out + '/锁', 'a')
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        sys.exit('!! 已经有一份在跑了')
    return f


def play(out, n, first, far, jobs, switch=0.0, center=None, foes=(), share=0.0):
    import panel

    M, N, hold, mu, box = Map(out), arena.names(), lock(out), threading.Lock(), out + '/对局.jsonl'
    done = {json.loads(l)['k'] for l in open(box) if l.endswith('\n')} if os.path.exists(box) else set()
    c, wild = M.zero() if center is None else center, np.load(panel.TEMPERS)

    def one(k):
        r, m = np.random.default_rng([first, k]), N[k % len(N)]
        if foes and r.random() < share:
            z, f, t = M.fix(np.round(c + draw(r, M, far), 2)), foes[int(r.integers(len(foes)))], int(r.integers(2))
            van = isinstance(panel.FOES[f], int)
            mine = panel.seat(t, general.BRAIN, True, M.options(t, [z])), M.genes(z)
            g = panel.play((m, first + k, t, mine, ([], None) if van else panel.foe(f, 1 - t, wild), panel.FOES[f] if van else 0))
            if g.pop('error'):
                return 0
            with mu, open(box, 'a') as o:
                o.write(json.dumps(dict(k=k, map=m, seat=t, foe=f, z=z.tolist(), **g), ensure_ascii=False) + '\n')
            return 1
        z = [[M.fix(np.round(c + draw(r, M, far), 2)) for _ in range(3 if switch else 1)] for _ in (0, 1)]
        cuts = [switching(r) if switch else [] for _ in (0, 1)]
        if switch and r.random() > switch:  # 这一局不换，从头到尾一种打法
            z = [[p[0]] * 3 for p in z]
        g = foster.play(job(M, m, first + k, z, cuts))
        if g['error']:
            return 0
        q = dict(k=k, map=m, z=[[v.tolist() for v in p] if switch else p[0].tolist() for p in z])
        if switch:
            q.update(cuts=cuts, scene=[scene(g['rows'][t], g['rows'][1 - t], cuts[t]) for t in (0, 1)])
        q.update(win={'win': 1.0, 'loss': 0.0}.get(g['result'], 0.5), me=g['me'], go=g['go'])
        with mu, open(box, 'a') as f:
            f.write(json.dumps(q, ensure_ascii=False) + '\n')
        return 1

    todo, t0 = [k for k in range(n) if k not in done], time.time()
    for k in range(0, len(todo), 1800):  # 每局占一个线程，一次几千局 Mac 开不了
        ok = sum(general.many(todo[k : k + 1800], jobs, one))
        print(f'{len(done) + k + len(todo[k : k + 1800])}/{n} 局，这一批能用 {ok}，{time.time() - t0:.0f} 秒', flush=True)
    del hold


def main():
    p = argparse.ArgumentParser()
    p.add_argument('what', choices=['axes', 'widen', 'grow', 'play', 'fit'])
    p.add_argument('out')
    p.add_argument('--src')
    p.add_argument('--old', help='widen：旧地图的目录；fit：局数合起来用的旧地图，逗号隔开')
    p.add_argument('--games', type=int, default=9000)
    p.add_argument('--first', type=int, default=300000)
    p.add_argument('--far', type=float, default=15, help='离出发点最远多少')
    p.add_argument('--switch', type=float, default=0)
    p.add_argument('--center')
    p.add_argument('--foes', default='', help='考官团里的名字，逗号隔开')
    p.add_argument('--share', type=float, default=0.35, help='几成的局对手是考官')
    p.add_argument('--extra', help='widen：别的办法算出来的好方向，也当成轴')
    p.add_argument('--screen', action='store_true', help='widen：再加十几个写死的数字')
    p.add_argument('--jobs', type=int, default=4)
    p.add_argument('--cloud', type=float, default=0)
    a = p.parse_args()
    if a.what == 'axes':
        return axes(a.out, a.src)
    if a.what == 'widen':
        return widen(a.out, a.old, a.src, screen=a.screen, extra=a.extra)
    if a.what == 'grow':
        return grow(a.out, a.old, a.src)
    if a.what == 'play':
        if a.cloud:
            cloud.SKIP += ['*.buys', '*.fields', '*.grounds', '*.done.csv', '*deeds.csv']
            cloud.start(a.cloud)
        c, foes = np.load(a.center)['z'] if a.center else None, a.foes.split(',') if a.foes else ()
        return play(a.out, a.games, a.first, a.far, a.jobs, a.switch, c, foes, a.share)
    import atlas_fit

    atlas_fit.fit(a.out, a.src, a.old.split(',') if a.old else ())


if __name__ == '__main__':
    main()
