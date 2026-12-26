#!/usr/bin/env python3
"""会看开局的她：每局先看开局就公开的朴素事实（陆路通不通、两家多远、矿离谁近、图多大），再定这局偏向哪种打法。
没有人告诉她“水图该造船”：每局随机抽一张图、两个出生点，双方在自己的打法附近大胆乱试，从输赢里学“这样的开局，往哪边挪更容易赢”，
一轮一轮挪。办法和解开小岛 1 号位的 puzzle.py 一样，只是一次解几百种开局。
bench/world.py learn 目录 --lib 开局库 --book 打法册 --start 陆路用的名字,水路用的名字 --rounds 5 --games 1200 [--old 旧地图,…] --cloud inf
bench/world.py exam 目录 --lib 开局库 --book 打法册 --who 看开局5,三代 --foes 第七期,340 改 --openings 100     只考留出的图
目录里要先有 轴.npz（bench/atlas.py）。每局都存，断了用同一条命令接着打。要用冻结的程序：RW_BUILD=…/build"""

import argparse, collections, json, os, sys, threading, time

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np

import atlas, atlas_fit, cloud, factory, foster, general, panel

FACTS = ['都一样', '陆路不通', '走路远', '直线远', '近矿多', '中间矿多', '第二口矿更近', '第三口矿更近', '图大', '只有飞机能到']


def phi(f):
    """开局的朴素事实 → 10 个数，每个大约在 -2 到 2"""
    near = (f['near'] + [0] * 5)[:5]
    v = [1, 1 - f['land'], f['land'] * (min(f['way'], 6) - 2.3) / 1.5, (min(f['line'], 5) - 2.3) / 1.1]
    v += [
        (min(f['mine'], 14) - 5) / 4,
        (min(f['middle'], 10) - 2.4) / 3,
        near[1] / 0.15,
        near[2] / 0.21,
        (min(f['size'], 4) - 1.3) / 1.1,
    ]
    v.append(1 - max(f['hover'], f['land']))
    return np.clip(np.array(v, float), -2, 2)


SOFT = 0.35  # 没打完的局，家底差最多加减几分；0 = 只看输赢，平局一律半分


def soft(q):
    """0 号位得几分：赢 1，输 0；没打完就看家底差"""
    v = q['win']
    return v if v in (0, 1) else 0.5 + SOFT * float(np.tanh(q.get('rich', 0)))


class Eye:
    """看开局定打法：从起点出发，每一轮学到的方向各挪一步"""

    def __init__(s, M, start, steps=(), far=5.0):
        s.M, s.start, s.steps, s.far = M, start, list(steps), far
        s.size = np.ones(M.dim)
        s.size[: M.n] = 3.3
        s.size[M.at[1] : M.at[2]], s.size[M.at[2] : M.at[4]], s.size[M.at[4] : M.at[5]] = 3.8, 2.0, 0.3
        s.size[M.at[M.where + 1] : M.at[M.where + 2]] = 0.5
        s.size[M.at[M.where + 2]] = 0.2
        s.size[M.at[M.where + 3] :] = 1.5

    def __call__(s, f):
        z = s.start[int(f[1] > 0)].copy()
        for G, q in s.steps:
            g = s.slope(z, f @ G, q) * s.size
            z = s.M.fix(z + s.far * g / (np.linalg.norm(g) + 1e-9) * s.size)
        return np.round(z, 2)

    def slope(s, z, g, q):
        """在这一点上，每个数再多一点，能多赢多少"""
        E = np.eye(s.M.dim) * 1e-2
        w = lambda Z: (lambda e: e @ g - e**2 @ q)(atlas_fit.effect(s.M, Z))
        return (w(z + E) - w(z - E)) / 2e-2


def wander(g, M, far):
    """在自己的打法附近乱试。一半的局什么都动一点；另一半只在一到三个方向上走得很远：
    大脑原来的偏好很强，轻轻推一把改不过来（水图上还是造坦克），走远了才看得出这个方向有没有用"""
    z = atlas.draw(g, M, far)
    if g.random() < 0.5:
        z[: M.n] = 0
        near = M.n - max(3, len(M.tags)) if g.random() < 0.4 else 0  # 最后几条以前从没试过，多给些机会，好不好还是看输赢
        for k in g.choice(np.arange(near, M.n), int(g.integers(1, 4)), replace=False):
            z[k] = round(float(g.choice([-1, 1]) * g.uniform(4, 16)), 2)
    return z


def table(M, R, F):
    """局 → 回归用的表。R：0 号位、1 号位各自的点（没有就是考官）和开局事实"""
    foes = sorted({q['foe'] for q in R if q.get('foe')})
    zero = np.zeros(M.dim)
    e = [atlas_fit.effect(M, [q['z'][t] if q['z'][t] is not None else M.zero() for q in R]) for t in (0, 1)]
    on = [np.array([q['z'][t] is not None for q in R])[:, None] for t in (0, 1)]
    e0 = atlas_fit.effect(M, M.zero()[None])
    e = [np.where(on[t], e[t] - e0, zero) for t in (0, 1)]
    e2 = [np.where(on[t], (e[t] + e0) ** 2 - e0**2, zero) for t in (0, 1)]
    f = [np.array([F[q['at']][t] for q in R]) for t in (0, 1)]
    X = [f[0][:, k : k + 1] * e[0] - f[1][:, k : k + 1] * e[1] for k in range(len(FACTS))]
    who = np.zeros((len(R), 2 * len(foes) + len(FACTS)))
    who[:, : len(FACTS)] = f[0] - f[1]
    for i, q in enumerate(R):
        if q.get('foe'):
            who[i, len(FACTS) + 2 * foes.index(q['foe']) + int(f[0][i, 1] > 0)] = 1 if q['z'][0] is None else -1
    return X, e2[1] - e2[0], who, np.array([q['y'] for q in R])


def fit(M, R, F, say, lam=(300.0, None, 1000.0)):
    """学一张“开局 × 打法”的表。看开局那几样要不要、收多紧，按整张图留出来检验"""
    X, Q, W, y = table(M, R, F)
    maps = sorted({q['at'][0] for q in R})
    fold = np.random.default_rng(5).permutation(len(maps))[[maps.index(q['at'][0]) for q in R]] % 5
    A = np.hstack([*X, Q, W])
    D, K = M.dim, len(FACTS)
    wt = np.array([q.get('wt', 1.0) for q in R])
    new = np.array([not q.get('old') for q in R])

    def pen(facts, water):
        each = [np.full(D, lam[0] if k == 0 else water if k in (1, K - 1) else facts) for k in range(K)]
        return np.concatenate([*each, np.full(D, lam[2]), np.full(W.shape[1], 1.0)])

    def miss(l):
        out = np.zeros(len(y))
        for j in range(5):
            te = fold == j
            if te.any():
                z = A[te] @ atlas_fit.solve(A[~te], y[~te], l, 6, wt[~te])[0]
                out[te] = np.logaddexp(0, z) - y[te] * z
        return out

    base = miss(pen(1e7, 1e7))
    E = {(a, b): miss(pen(a, b)) for a, b in ((1e7, 300.0), (1e7, 1000.0), (1000.0, 300.0), (3000.0, 300.0), (10000.0, 300.0))}
    for k, v in E.items():
        d = (base - v)[new]
        say(
            f'    看陆路通不通（收缩 {k[1]:.0f}）看别的（收缩 {k[0]:.0f}）：没见过的图上，每局误差少 {1e3 * d.mean():.1f}/千（t = {d.mean() / (d.std() / len(d) ** 0.5):.1f}）'
        )
    best = min(E, key=lambda k: E[k][new].mean())
    w, _ = atlas_fit.solve(A, y, pen(*best), 12, wt)
    return w[: D * K].reshape(K, D), np.maximum(w[D * K : D * K + D], 0.0)


def carry(d, M, upto):
    """接着别处学过的几步走：旧地图上的每一步换算到新地图"""
    m, r = atlas.Map(d), []
    for k in range(1, upto + 1):
        w, new = np.load(f'{d}/轮{k}.npz'), dict(G=np.zeros((len(FACTS), M.dim)), q=np.zeros(M.dim))
        for p in range(len(m.at) - 1):
            n = min(m.at[p + 1] - m.at[p], M.at[p + 1] - M.at[p])
            new['G'][:, M.at[p] : M.at[p] + n] = w['G'][:, m.at[p] : m.at[p] + n]
            new['q'][M.at[p] : M.at[p] + n] = w['q'][m.at[p] : m.at[p] + n]
        r.append((new['G'], new['q']))
    return r


def old(dirs, M, wt=1.0):
    """以前打的局也用上；wt：每局算多少分量"""
    R = []
    for d in dirs:
        m, L = atlas.Map(d), factory.rows(d + '/对局.jsonl')
        for q in L:
            if 'at' in q:  # 看开局的局
                z = [None if z is None else atlas_fit.lift(M, np.array(z), m) for z in q['z']]
                R.append(dict(at=tuple(q['at']), z=z, foe=q['foe'], y=soft(q), wt=wt, old=int(wt < 1)))
                continue
            if 'cuts' in q and any(p[0] != p[1] for p in q['z']):
                continue  # 中途换过打法的不要
            up = lambda z: atlas_fit.lift(M, np.array(z), m)
            if 'foe' in q:
                z = [up(q['z']), None][:: 1 if q['seat'] == 0 else -1]
                R.append(dict(at=(q['map'], 0, 1), z=z, foe=q['foe'], y=q['score'] if q['seat'] == 0 else 1 - q['score'], old=1))
            else:
                R.append(dict(at=(q['map'], 0, 1), z=[up(p[0]) if 'cuts' in q else up(p) for p in q['z']], y=q['win'], old=1))
    return R


def learn(a, M, B, say):
    P = factory.library(a.lib)
    P = [p for p in P if p[3]['line'] > 0.7]  # 两家几乎挨着的不要
    F = {p[:3]: [phi(p[3]), phi(p[4])] for p in P}
    eye = Eye(M, [B[k] for k in a.start.split(',')], far=a.step)
    box, mu, wild = a.out + '/对局.jsonl', threading.Lock(), np.load(panel.TEMPERS)
    foes, past = (
        a.foes.split(',') if a.foes else [],
        [q for q in old(a.old.split(',') if a.old else [], M, a.past) if q['at'] in F],
    )
    end = [f'-Drwbrain.early={a.early}']
    by = [collections.defaultdict(list), collections.defaultdict(list)]  # 陆路通的、不通的，分开抽
    for p in P:
        by[int(p[3]['land'] == 0)][p[0]].append(p)
    names = [sorted(b) for b in by]
    if a.begin:
        open(a.out + '/起点.txt', 'w').write(a.begin)
    eyes = [load(a.out, M, B, a.start, a.step, 0)]  # 每学一轮，后面开的局就用新的
    while os.path.exists(f'{a.out}/轮{len(eyes)}.npz'):
        w = np.load(f'{a.out}/轮{len(eyes)}.npz')
        eyes.append(Eye(M, eye.start, [*eyes[-1].steps, (w['G'], w['q'])], a.step))
    R = factory.rows(box)
    fin = [len(R)]

    def pick(g):
        w = int(g.random() < a.water)
        m, i, j, *_ = (v := by[w][names[w][int(g.integers(len(names[w])))]])[int(g.integers(len(v)))]
        return m, i, j

    def one(k):
        r, g = len(eyes) - 1, np.random.default_rng([a.first, 77, k])
        eye, seed = eyes[r], a.first + 100000 + k
        m, i, j = pick(g)
        f, side, z, foe = F[m, i, j], int(g.integers(2)), [None, None], None
        if foes and g.random() < a.share:
            foe = foes[int(g.integers(len(foes)))]
        for t in (0, 1):
            if foe is None or t == side:
                z[t] = M.fix(np.round(eye(f[t]) + wander(g, M, a.far + (5 if r == 0 else 0)), 2))
        opt = [f'-Drwbrain.spots={i},{j}']
        dry = f[0][1] == 0  # 第 1 样事实是“陆路不通”
        plus = f',{a.extra}' if a.extra and not (a.wet and dry) else ''
        if foe is None:
            both = sum((M.options(t, [z[t]]) for t in (0, 1)), opt)
            job = list(atlas.job(M, m, seed, [[z[0]], [z[1]]])[:5])
            job[2] = [(b, n, x + plus) for b, n, x in job[2]]
            q = foster.play((*job, both + end))
            if q['error']:
                return
            q = dict(win={'win': 1.0, 'loss': 0.0}.get(q['result'], 0.5), rich=q['rich'], me=q['me'], go=q['go'])
        else:
            van, t = isinstance(panel.FOES[foe], int), side
            mine = panel.seat(t, general.BRAIN, True, M.options(t, [z[t]]) + opt + end), M.genes(z[t]) + plus
            them, level = (([], None), panel.FOES[foe]) if van else (panel.foe(foe, 1 - t, wild), 0)
            q = panel.play((m, seed, t, mine, them, level))
            if q.pop('error'):
                return
            q['win'] = q['score'] if t == 0 else 1 - q['score']
        q.update(r=r, k=k, at=[m, i, j], foe=foe, z=[None if v is None else v.tolist() for v in z])
        with mu:
            with open(box, 'a') as o:
                o.write(json.dumps(q, ensure_ascii=False) + '\n')
            fin[0] += 1

    def study():
        """学一次：用到现在为止所有的局"""
        t0, r = time.time(), len(eyes)
        R = [dict(q, at=tuple(q['at']), y=soft(q)) for q in factory.rows(box)]
        for v in range(r):
            G = [q for q in R if q['r'] == v]
            for name, hit in (('陆路通', 0), ('陆路不通', 1)):
                V = [q for q in G if (F[q['at']][0][1] > 0) == hit]
                w = np.array([q['score'] for q in V if q['foe']])
                if len(w) > 9:
                    say(
                        f'学了 {v} 轮的她 {name}：{len(V)} 局，打满时间的 {100 * np.mean([q["win"] == 0.5 for q in V]):.0f}%；'
                        f'边试边打，对考官 {len(w)} 局得 {100 * w.mean():.0f}% ±{196 * w.std() / len(w) ** 0.5:.0f}'
                    )
        W, q = fit(M, past + R, F, say)
        np.savez(f'{a.out}/轮{r}.npz', G=W, q=q)
        eyes.append(Eye(M, eye.start, [*eyes[-1].steps, (W, q)], a.step))
        say(f'—— 第 {r} 轮学完：{len(R)} 局，{time.time() - t0:.0f} 秒')

    slow = {p[0] for p in P if not p[3]['land'] or p[3]['size'] > 1.5}
    cloud.FIRST[0] = lambda cmd: any(x.startswith('maps/skirmish/') and x[14:] in slow for x in cmd)
    while len(eyes) <= a.rounds:
        need = (len(eyes) - a.head) * a.games - fin[0]
        if need > 0.15 * a.games:  # 每轮总有几局太长回不来，差一点就不补了
            k0 = 1 + max((q['k'] for q in factory.rows(box)), default=-1)
            general.many(range(k0, k0 + need), a.jobs, one)
        study()


def load(d, M, B, start, step, upto=99):
    r, f = [np.load(f'{d}/轮{k}.npz') for k in range(1, upto + 1) if os.path.exists(f'{d}/轮{k}.npz')], d + '/起点.txt'
    begin = carry(*(lambda a, n: (a, M, int(n)))(*open(f).read().strip().split(':'))) if os.path.exists(f) else []
    return Eye(M, [B[k] for k in start.split(',')], [*begin, *((w['G'], w['q']) for w in r)], step)


def exam(a, M, B, say):
    """留出的图上，同样的题：会看开局的她（“看开局N”= 学了 N 轮）和一直用同一种打法的她"""
    P = [
        p
        for p in factory.library(a.lib, not a.seen)
        if p[3]['line'] > 0.7 and not (a.sea and p[3]['land']) and (p[3]['hover'] or not a.hover)
    ]
    P = factory.draw(P, a.openings, 11)
    box, mu, wild = a.out + ('/考试-练过的图.jsonl' if a.seen else '/考试.jsonl'), threading.Lock(), np.load(panel.TEMPERS)
    done, eyes = {tuple(q['key']) for q in factory.rows(box)}, {}
    J = [
        (w, f, m, i, j, a.first + s, t)
        for s in range(a.each)
        for m, i, j, *_ in P
        for f in a.foes.split(',')
        for w in a.who.split(',')
        for t in (0, 1)
    ]
    F = {p[:3]: p[3:] for p in P}
    end = lambda side: (side[0] + [f'-Drwbrain.early={a.early}'], side[1])

    def one(k):
        w, f, m, i, j, s, t = k
        w, _, new = w.partition('*')  # 看开局0*3+：同样的打法，换成 --mind 里第 3 轮的网络
        plus, w, new = k[0].endswith('+'), w.rstrip('+'), new.rstrip('+')  # 带 + 的：另加 --extra 里的数字
        if w.startswith('看开局'):
            z = eyes.setdefault(w, load(a.out, M, B, a.start, a.step, int(w[3:])))(phi(F[m, i, j][t]))
        else:
            z = B[w] if w in B else M.zero()
        mine = (
            panel.foe(w, t, wild) if w in panel.FOES and w not in B else factory.seat(M, z, t)
        )  # 考官的名字也能当考生，例如 App 版
        if plus and not (a.wet and F[m, i, j][t]['land']):
            mine = mine[0], f'{mine[1]},{a.extra}'.strip(',')
        if new:
            o = f'-Drwbrain.buy.{t}='
            mine = [o + os.path.abspath(f'{a.mind}/脑{new}.mind') if v.startswith(o) else v for v in mine[0]], mine[1]
        van = isinstance(panel.FOES[f], int)
        g = panel.play(
            (
                m,
                s,
                t,
                end(factory.spot(mine, i, j)),
                ([], None) if van else panel.foe(f, 1 - t, wild),
                panel.FOES[f] if van else 0,
            )
        )
        if not g.pop('error'):
            with mu, open(box, 'a') as o:
                o.write(json.dumps(dict(key=k, **g), ensure_ascii=False) + '\n')

    J = [k for k in J if k not in done]
    for k in range(0, len(J), 1800):
        general.many(J[k : k + 1800], a.jobs, one)
    T = {tuple(q['key']): q for q in factory.rows(box)}
    for name, hit in (
        ('全部', lambda k: True),
        ('陆路通', lambda k: F[k[2:5]][0]['land'] > 0),
        ('陆路不通', lambda k: F[k[2:5]][0]['land'] == 0),
    ):
        for w in a.who.split(','):
            V = [q for k, q in T.items() if k[0] == w and k[2:5] in F and hit(k)]
            if not V:
                continue
            v = np.array([q['score'] for q in V])
            x = [
                v_['score'] - T[(a.who.split(',')[-1], *k[1:])]['score']
                for k, v_ in T.items()
                if k[0] == w and k[2:5] in F and hit(k) and (a.who.split(',')[-1], *k[1:]) in T
            ]
            by = collections.defaultdict(list)
            for k, q in T.items():
                if k[0] == w and k[2:5] in F and hit(k):
                    by[k[1]].append(q['score'])
            say(
                f'{name} {w}：{len(v)} 局 {100 * v.mean():.1f}% ±{196 * v.std() / len(v) ** 0.5:.1f}，同题比 {a.who.split(",")[-1]} {100 * np.mean(x):+.1f} ±{196 * np.std(x) / len(x) ** 0.5:.1f}；'
                + '，'.join(f'{f} {100 * np.mean(s):.0f}' for f, s in by.items())
            )


def main():
    p = argparse.ArgumentParser()
    p.add_argument('what', choices=['learn', 'exam'])
    p.add_argument('out')
    p.add_argument('--lib', required=True)
    p.add_argument('--book', required=True)
    p.add_argument('--start', default='三代,小岛解')
    p.add_argument('--old', default='')
    p.add_argument('--foes', default='')
    p.add_argument('--share', type=float, default=0.4)
    p.add_argument('--rounds', type=int, default=5)
    p.add_argument('--games', type=int, default=1200, help='每打完多少局学一次')
    p.add_argument('--begin', default='', help='learn：接着别处学过的几步走，目录:几步')
    p.add_argument('--past', type=float, default=1.0, help='learn：--old 里的局每局算多少分量')
    p.add_argument('--water', type=float, default=0.5, help='几成的局放在陆路不通的开局上')
    p.add_argument('--head', type=int, default=0, help='先用旧局学几轮，再开始打')
    p.add_argument('--far', type=float, default=13)
    p.add_argument('--step', type=float, default=5)
    p.add_argument('--who', default='')
    p.add_argument('--seen', action='store_true', help='exam：考练过的图')
    p.add_argument('--mind', default='', help='exam：名字里 *3 的网络在哪个目录')
    p.add_argument('--soft', type=float, default=0.35, help='learn：没打完的局，家底差最多加减几分；0 = 平局一律半分')
    p.add_argument('--wet', action='store_true', help='--extra 只在陆路不通时才加：过海的动作在陆地图上有害')
    p.add_argument('--hover', action='store_true', help='exam：只考气垫到得了的开局')
    p.add_argument('--sea', action='store_true', help='exam：只考陆路不通的开局')
    p.add_argument('--extra', default='', help='exam：名字后面带 + 的打法另加的数字')
    p.add_argument('--early', type=int, default=4, help='exam：家底差几倍满一分钟就算赢；0 = 真打到底，发布前必考')
    p.add_argument('--openings', type=int, default=100)
    p.add_argument('--each', type=int, default=1)
    p.add_argument('--first', type=int, default=3000000)
    p.add_argument('--jobs', type=int, default=4)
    p.add_argument('--cloud', type=float, default=0)
    a = p.parse_args()
    global SOFT
    SOFT = a.soft
    hold, t0, M, q = atlas.lock(a.out), time.time(), atlas.Map(a.out), np.load(a.book)
    if a.cloud:
        cloud.SKIP += ['*.buys', '*.fields', '*.grounds', '*.done.csv', '*deeds.csv']
        cloud.start(a.cloud)
    note = open(a.out + '/结果.txt', 'a')
    say = lambda x: (print(x, flush=True), print(x, file=note, flush=True))
    (learn if a.what == 'learn' else exam)(a, M, {k: q[k] for k in q.files}, say)
    print(f'{time.time() - t0:.0f} 秒', flush=True)
    del hold


if __name__ == '__main__':
    main()
