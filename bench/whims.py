#!/usr/bin/env python3
"""她能不能有自己的运营？不训练，先看有没有。
每局给她一个随机的“性子”：对每种选择的朴素特征（多贵、多快、射程、是不是建筑……）各有一点整局不变的偏好，
前 4 分钟、4 到 10 分钟、10 分钟以后各一套。全是随机数，不起名字，不写打法。对手是没有性子的她自己。
先海选，再用新题复赛，最后用新题决赛：每一关都换题，免得把运气当本事。
--army：第二批，双方都换上学出来的指挥，指挥也有性子（她才有可能快攻、牵制）。
用法：RW_BUILD=…/build bench/whims.py 目录 --cloud inf    断了用同一条命令接着跑"""

import argparse, json, os, shutil, sys, tempfile, time

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np

import arena, cloud, general, records

A, LOOK = 41, (180, 360, 600)  # 第几秒看家底
# 各特征平时的波动（records.choices 量的，太小的按 0.3 算）：让每种特征的偏好一样有分量
SIZES = (0.05, 0.3, 0.6, 1.0, 1.5)  # 性子多大；0.05 几乎没有，用来看纯运气能差多少；试过 3 以上：乱打，全输


# 指挥各特征的波动，4 局量的
URGE = np.array(
    [0.24, 0.4, 0.35, 0.26, 0.24, 0.26, 0.15, 0.19, 0.17, 0.41, 0.17, 0.5, 0.32, 0.14, 0.52, 0.53, 0.66, 0.78, 1.18]
    + [0.88, 0.61, 0.34, 0.87, 0.64, 0.69, 1.05, 0.52, 0.64, 0.45, 0.15, 0.07, 0.5, 0.41, 0.17, 0.5, 0.34, 0.66, 0.38]
)


def spread(n_games=6):
    """打几局，量每种特征在同一次选择里各选项差多少"""
    F = []
    for k in range(n_games):
        g, d = one((arena.names()[k], 1, None, None), keep=True)
        for t in (0, 1):
            F += [c[4][:, :A] / 100 for c in records.choices(f'{d}/log/team{t}.buys') if len(c[4]) > 1]
        shutil.rmtree(os.path.dirname(d), ignore_errors=True)
    return np.sqrt(np.mean([f.var(0) for f in F], 0))


ARMY = False  # 双方用学出来的指挥
COLS = list(range(13))  # 看家底的哪几项；有指挥的性子时再加上“知道敌人几个矿”“多久没去敌人老家”


def march(f):
    """部队怎么走：开局、中期、后期各 14 项，加上第一次过半场是第几分钟。都从她自己下的命令里数，只用来比像不像"""
    r, q = general.orders(f), []
    if not r:
        return None
    sec = np.array([c[0] for c in r])
    X = np.array([c[3] for c in r]) / 100.0
    Y = np.array([c[4][c[1]] for c in r]) / 100.0
    old = np.zeros(14)
    for a, b in ((0, 240), (240, 600), (600, 1e9)):
        i = (sec >= a) & (sec < b)
        if i.any():  # 这一段没下过令（局太短）就沿用上一段
            x, k = X[i], Y[i, :11].mean(0)
            goal = [k[0], k[1] + k[2], k[3], k[4] + k[5] + k[6], k[7], k[8], k[9], k[10], Y[i, 11].mean()]
            old = np.r_[
                np.array(goal) * 10,
                x[:, 31].mean() * 5,
                np.quantile(x[:, 31], 0.1) * 5,
                x[:, 29].mean() * 5,
                x[:, 46].mean() * 5,
                x[:, 33].mean() * 2,
            ]
        q.append(old)
    out = sec[X[:, 28] > 0.5]
    return [round(float(v), 2) for v in np.r_[np.concatenate(q), min(out.min() / 60 if len(out) else 15, 15)]]


def style(r):
    """家底：三个时刻各有多少矿、厂、兵"""
    i = [min(np.searchsorted(r[:, 0], q), len(r) - 1) for q in LOOK]
    return [round(float(v), 2) for v in r[i][:, [records.H + c for c in COLS]].ravel()] if len(r) else None


def one(j, keep=False):
    """whim：买兵的性子 3x41，后面可以接指挥的性子 3x38"""
    m, seed, whim, side = j
    a = argparse.Namespace(work=tempfile.mkdtemp(prefix='rww-', dir='/tmp'), min=25, plan='', versus='')
    x = ['-Drwbrain.rows=true', '-Drwbrain.early=4', f'-Drwbrain.guess={general.GUESS}']
    for t in (0, 1):
        x += [f'-Drwbrain.mind.{t}=fixed', f'-Drwbrain.buy.{t}={general.BRAIN}', f'-Drwbrain.heat.{t}=0.3']
        x += [f'-Drwbrain.micro.{t}={general.HANDS}']
        if ARMY:
            x += [f'-Drwbrain.general.{t}={general.B}指挥-模仿.mind', f'-Drwbrain.calm.{t}=0.3', '-Drwbrain.hold=8']
    if whim is not None:
        v = [f'{q:.2f}' for q in np.ravel(whim)]
        x.append(f'-Drwbrain.whim.{side}=' + ','.join(v[: 3 * A]))
        if len(v) > 3 * A:
            x.append(f'-Drwbrain.urge.{side}=' + ','.join(v[3 * A :]))
    a.extra = lambda _: x
    g = arena.play((m, seed, side or 0, 0, a))
    if keep:
        return g, g['dir']
    X = [records.rows(f'{g["dir"]}/log/team{t}.rows.csv') for t in (0, 1)]
    go = [march(f'{g["dir"]}/log/team{t}.orders') for t in (0, 1)] if ARMY else [None, None]
    shutil.rmtree(a.work, ignore_errors=True)
    s = side or 0

    return dict(
        error=g['error'],
        score={'win': 1.0, 'loss': 0.0}.get(g.get('result'), 0.5),
        minutes=g.get('minutes', 0),
        me=style(X[s]),
        foe=style(X[1 - s]),
        go=go[s],
        went=go[1 - s],
    )


def stage(out, name, who, W, seeds, jobs):
    """who 里的每个性子，每张图、每个出生点、每颗种子各一局"""
    f = f'{out}/{name}.jsonl'
    R = [json.loads(l) for l in open(f)] if os.path.exists(f) else []
    done = {tuple(r['key']) for r in R}
    J = [(w, m, s, t) for w in who for m in arena.names() for s in seeds for t in (0, 1) if (w, m, s, t) not in done]
    for k in range(0, len(J), 1800):  # 每局占一个线程，一次几千局 Mac 开不了；打完一批就存
        part = J[k : k + 1800]
        for (w, m, s, t), r in zip(part, general.many([(m, s, W[w], t) for w, m, s, t in part], jobs, one)):
            if not r['error']:
                R.append(dict(key=(w, m, s, t), **r))
        with open(f + '.tmp', 'w') as o:
            o.writelines(json.dumps(r) + '\n' for r in R)
        os.replace(f + '.tmp', f)
        print(f'{name} {k + len(part)}/{len(J)} 局，能用的一共 {len(R)}', flush=True)
    return R


def table(R, who):
    """每个性子：得分、误差、和原来的她差多远（以原来自己的波动为 1）。两半：造什么（me/foe），部队怎么走（go/went）"""

    def apart(mine, other):
        base = {}
        for r in R:
            if r.get(other):
                base.setdefault((r['key'][1], r['key'][3]), []).append(r[other])
        base = {k: (np.mean(v, 0), np.std(v, 0)) for k, v in base.items()}
        if not base:
            return {}
        sd = np.sqrt(np.mean([s**2 for _, s in base.values()], 0)) + 0.15
        # 对手坐在另一个出生点，所以和“同一出生点上没有性子的她”比
        z = {}
        for r in R:
            if r.get(mine):
                z.setdefault(r['key'][0], []).append((np.array(r[mine]) - base[r['key'][1], 1 - r['key'][3]][0]) / sd)
        return {w: np.mean(v, 0) for w, v in z.items()}

    made, went, T = apart('me', 'foe'), apart('go', 'went'), {}
    score = {}
    for r in R:
        score.setdefault(r['key'][0], []).append(r['score'])
    for w in who:
        v, z = np.array(score[w]), made[w]
        if w in went:
            z = np.r_[z, went[w]]
        T[w] = v.mean(), 1.96 * v.std() / len(v) ** 0.5, float(np.sqrt((z**2).mean())), z, len(v)
    return T


NAMES = '钱 一级矿 二级矿 三级矿 工程兵 陆军厂 空军厂 船厂 能造重坦 陆军 空军 船 炮塔 找到的敌矿 没去敌家多久'.split()
GO = '回家 去自己的矿 打敌矿 打敌老家 打敌工人 打敌军 会合 不动 进攻 离敌家多远 最近到过敌家多远 绕侧面 几队 每队多大'.split()


def halves(z):
    """造什么差多远，怎么走差多远"""
    n = 3 * len(COLS)
    return [float(np.sqrt((q**2).mean())) if len(q) else 0.0 for q in (z[:n], z[n:])]


def niches(T, who, n, rounds=50):
    """按运营像不像自动分成 n 堆（k-means），不看得分，也不起名字"""
    Z, r = np.array([T[w][3] for w in who]), np.random.default_rng(1)
    C = [Z[r.integers(len(Z))]]
    while len(C) < min(n, len(Z)):  # 起点尽量分散
        d = np.min([((Z - c) ** 2).sum(1) for c in C], 0)
        C.append(Z[d.argmax()])
    C = np.array(C)
    for _ in range(rounds):
        k = ((Z[:, None] - C[None]) ** 2).sum(2).argmin(1)
        C = np.array([Z[k == i].mean(0) if (k == i).any() else C[i] for i in range(len(C))])
    return {w: int(q) for w, q in zip(who, k)}


def pick(T, who, n, each, floor):
    """每一堆里各取得分最高的几个：强的要，和大家不一样的也要，只有太弱的不要"""
    who = [w for w in who if T[w][0] >= floor]  # 先去掉太弱的再分堆：乱打一气的彼此差得最远，会把堆占光
    k, r = niches(T, who, n), []
    for i in range(n):
        r += sorted([w for w in who if k[w] == i], key=lambda w: -T[w][0])[:each]
    return r, k


def tell(z, n=5):
    L = [f'{t // 60} 分{NAMES[c]}' for t in LOOK for c in range(len(COLS))]
    L += [f'{t}{g}' for t in ('开局', '中期', '后期') for g in GO] + ['第一次过半场']
    return '，'.join(f'{L[k]}{z[k]:+.1f}' for k in np.argsort(-np.abs(z))[:n])


def main():
    p = argparse.ArgumentParser()
    p.add_argument('out')
    p.add_argument('--each', type=int, default=60, help='每种大小几个性子')
    p.add_argument('--army', help='第二批：指挥也有性子；后面写第一批的目录')
    p.add_argument('--jobs', type=int, default=4)
    p.add_argument('--cloud', type=float, default=0)
    a = p.parse_args()
    os.makedirs(a.out, exist_ok=True)
    if a.army:
        global ARMY, SIZES, COLS
        ARMY, SIZES, COLS = True, (0.05, 0.5, 1.0, 1.5, 2.0), COLS + [18, 21]
    f = a.out + '/性子.npz'
    if not os.path.exists(f):
        sd = spread()
        r = np.random.default_rng(2026)
        size = np.repeat(SIZES, [a.each // 3] + [a.each] * (len(SIZES) - 1))
        W = r.normal(size=(len(size), 3, A)) * size[:, None, None] / np.maximum(sd, 0.3)
        W[:, :, sd < 1e-3] = 0  # 各选项都一样的特征，偏好没有意义
        if ARMY:  # 指挥的性子大小照 SIZES；买兵的性子：一半来自上一批复赛的前 20 名，一半新抽一个小的，另有两成没有
            U = r.normal(size=(len(size), 3, 38)) * size[:, None, None] / np.maximum(URGE, 0.3)
            old = np.load(a.army + '/性子.npz')['W']
            R = [json.loads(l) for l in open(a.army + '/复赛.jsonl')]
            T = table(R, {q['key'][0] for q in R})
            good = sorted(T, key=lambda w: -T[w][0])[:20]
            for w in range(len(size)):
                x = r.random()
                W[w] = (
                    0 if size[w] < 0.1 or x < 0.2 else old[r.choice(good)] if x < 0.6 else W[w] / size[w] * r.choice([0.3, 0.6])
                )
            W = np.concatenate([W.reshape(len(size), -1), U.reshape(len(size), -1)], 1)
        np.savez(f, W=W, size=size, sd=sd)
    z = np.load(f)
    W, size = z['W'], z['size']
    if a.cloud:
        cloud.SKIP += ['*.buys', '*.fields', '*.done.csv', '*deeds.csv']
        cloud.start(a.cloud)
    L = open(a.out + '/结果.txt', 'a')
    say = lambda *x: (print(*x, flush=True), print(*x, file=L, flush=True))
    t0, who = time.time(), list(range(len(W)))
    R = stage(a.out, '海选', who, W, [70000 + 5000 * ARMY], a.jobs)
    if ARMY:  # 开打以后才加上“怎么走”：前面没记到的，换新题补一遍，顺便多一次考试
        seen = {r['key'][0] for r in R if r.get('go')}
        lack = sorted(set(who) - seen)
        if lack:
            R = R + stage(a.out, '海选补', lack, W, [74000], a.jobs)
    T = table(R, who)
    say(f'海选 {len(R)} 局，{time.time() - t0:.0f} 秒。对手是没有性子的她自己，50% = 一样强')
    for s in SIZES:
        q = [T[w] for w in who if size[w] == s]
        v = np.array([x[0] for x in q])
        say(
            f'  性子 {s}：{len(q)} 个，平均得分 {100 * v.mean():.0f}%，最好 {100 * v.max():.0f}%，运营差多远 {np.mean([x[2] for x in q]):.2f}'
        )
    real = [w for w in who if size[w] > 0.1]
    best, _ = pick(T, real, 35, 3, 0.3)
    R2 = stage(a.out, '复赛', best, W, [71000 + 5000 * ARMY, 71001 + 5000 * ARMY], a.jobs)
    T2 = table(R2, best)
    say(
        f'复赛 {len(R2)} 局（新题）：按运营分 35 堆，每堆最多取 3 个，共 {len(best)} 个；'
        f'平均 {100 * np.mean([T[w][0] for w in best]):.0f}% → {100 * np.mean([T2[w][0] for w in best]):.0f}%'
    )
    last, _ = pick(T2, best, 30, 1, 0.38)  # 最多 30 种不同的运营，每种留最强的一个
    ctrl = [w for w in who if size[w] < 0.1][:3]  # 对照：几乎没有性子的，打一样多局，看纯运气能差多远
    R3 = stage(a.out, '决赛', last + ctrl, W, [72000 + 5000 * ARMY + k for k in range(12)], a.jobs)
    T3 = table(R3, last + ctrl)
    same = np.mean([T3[w][2] for w in ctrl])
    line = max(0.2, 1.5 * same)  # 0.2：再小就算不是运气，看起来也没什么两样
    say(f'决赛 {len(R3)} 局（新题），{len(last)} 个，另有 {len(ctrl)} 个对照：纯运气差 {same:.2f}')
    for w in sorted(last, key=lambda w: -T3[w][0]):
        s, e, d, zz, n = T3[w]
        say(
            f'  第 {w} 号（{size[w]}）：{100 * s:.0f}% ±{100 * e:.0f}（{n} 局），差多远 {d:.2f}（造什么 {halves(zz)[0]:.2f}，怎么走 {halves(zz)[1]:.2f}）；{tell(zz, 7)}'
        )
    M = np.array([[((T3[p][3] - T3[q][3]) ** 2).mean() ** 0.5 for q in last] for p in last])
    np.savez(a.out + '/决赛.npz', who=last, score=[T3[w][0] for w in last], z=[T3[w][3] for w in last], apart=M)

    def apart(ks):
        """从最不一样的开始留，和已经留下的太像就不要"""
        keep = []
        for k in sorted(ks, key=lambda k: -T3[last[k]][2]):
            if T3[last[k]][2] > line and all(M[k, q] > line for q in keep):
                keep.append(k)
        return [last[k] for k in keep]

    good = apart([k for k, w in enumerate(last) if T3[w][0] >= 0.47])
    odd = apart([k for k, w in enumerate(last) if 0.38 <= T3[w][0] < 0.47])
    say(f'“明显不同” = 差别超过 {line:.2f}')
    say(f'不弱（≥47%）又彼此明显不同：{len(good)} 个 {good}')
    say(f'暂时弱一点（38–47%）但很不一样，留着练：{len(odd)} 个 {odd}')


if __name__ == '__main__':
    main()
