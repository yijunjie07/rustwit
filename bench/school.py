#!/usr/bin/env python3
"""教运营：先模仿，再自己练。
1. 上课：手写规则版每局换一种风格去打各种对手，只留赢的那一方的每次选择，学“这种局势下，各个选择各有多大可能”。
2. 实战：自己和各种对手打，用裁判看每次选择之后局面变好还是变坏，把好选择的概率调高一点；每轮考试，变差就退回。
用法：.venv/bin/python bench/school.py --out 目录 [--teach 800] [--games 800,800,…] [--jobs 8]   断线后用同一条命令接着练。
裁判能看双方真实家底，只在训练里用；大脑只看自己侦察到的。"""

import argparse, os, pickle, random, shutil, sys, tempfile, time
from concurrent.futures import ThreadPoolExecutor
import numpy as np

P = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ap = argparse.ArgumentParser()
ap.add_argument('--out', required=True)
ap.add_argument('--teach', type=int, default=800)
ap.add_argument('--games', default='800,800,800,800,800,800')
ap.add_argument('--jobs', type=int, default=4)
ap.add_argument('--min', type=int, default=25)
ap.add_argument('--eval', type=int, default=2, help='每轮考试用几个新种子')
ap.add_argument('--dare', type=float, default=0.3)
ap.add_argument('--foe', default='', help='应变考试的固定对手')
ap.add_argument('--maps', default='Beach,Big Is,Dire,Fire,Hills,Ice,Lake,Small,Two')
ap.add_argument('--from', dest='start', help='不上课，从这份 大脑N（不带后缀）接着练')
ap.add_argument('--lr', type=float, default=3e-4)
ap.add_argument('--step', type=float, default=0.03, help='每轮最多改动多少')
ap.add_argument('--credit', type=float, default=1, help='单位战绩占多大分量')
ap.add_argument('--curious', type=float, default=0.01, help='鼓励多样')
ap.add_argument('--guess', default='', help='猜对手的权重（bench/guess.py 训练出来的）')
ap.add_argument('--mix', default='.4,.25,.35', help='实战对手：自己和旧版自己,手写规则的各种风格,原版,偏科的自己')
if __name__ == '__main__':
    A = ap.parse_args()
else:
    A = ap.parse_args(['--out', tempfile.gettempdir()])
os.environ.setdefault('OMP_NUM_THREADS', '4')
sys.path.insert(0, P + '/bench')
sys.dont_write_bytecode = True
import referee
from nets import Net, Pile, odds, scale, soft, wide
from records import F, S, choices, deeds, fights, rows
from referee import TRY, credit, gains, judge

R = random.Random(11)
OUT = os.path.abspath(A.out)
# 老师的风格：只动运营和造兵，不动打仗
STYLE = [
    '',
    'workersEarly=4,workersMax=8,expandFirst=600,upgradeAt=8',
    'upgradeAt=2,mineUpgrade=9,t3Power=2500,t3Ratio=0.8,saveShare=1',
    'upgradeAt=9,saveShare=0.1,factoryMax=9,factoryMoney=1200,factory2At=3',
    'airEvery=1,factoryMax=8,factoryMoney=1500',
    'light=10,heavy=5',
    'hover=10',
    'artillery=8,artilleryShare=0.5,artilleryAt=1000',
    'factoryAt=1,factory2At=3,light=9,factoryUpgrade=4',
    'heavy=12,factoryUpgrade=10,upgradeAt=3',
]
MANIA = ['air', 'sea', 'wall', 'hover', 'guns', 'swarm']


def style():
    n = R.choices([0, 1, 2], [0.3, 0.45, 0.25])[0]
    return ','.join(filter(None, R.sample(STYLE, n)))


def say(*a):
    t = ' '.join(map(str, a))
    open(OUT + '/过程.txt', 'a').write(t + '\n')
    try:
        print(t, flush=True)
    except OSError:
        pass  # 连接断了也接着练


referee.say = say


def game(j, early=0, mins=0):
    """who[t]：'' 原版；'rules…' 手写规则（冒号后是风格）；否则一份权重文件，后面可以加 @偏科"""
    import arena

    m, seed, side, who, level, heat = j
    van = '' in who
    a = argparse.Namespace(
        work=tempfile.mkdtemp(prefix='rwb-', dir='/tmp'), min=mins or A.min, plan='', versus=None if van else ''
    )
    plan = lambda t: who[t][6:] if who[t].startswith('rules') else ''
    a.plan = plan(side)
    if not van:
        a.versus = plan(1 - side)
    a.extra = lambda s: (
        ['-Drwbrain.rows=true', f'-Drwbrain.heat={heat}', f'-Drwbrain.early={early}']
        + ([f'-Drwbrain.guess={os.path.abspath(A.guess)}'] if A.guess else [])
        + [f'-Drwbrain.mind.{t}=fixed' for t in (0, 1)]
        + [
            q
            for t in (0, 1)
            if who[t] and not who[t].startswith('rules')
            for q in (f"-Drwbrain.buy.{t}={who[t].split('@')[0]}", f"-Drwbrain.mania.{t}={(who[t] + '@').split('@')[1]}")
        ]
    )
    g = arena.play((m, seed, side, level, a))
    d = g['dir']
    o = open(d + '/out.txt', errors='replace').read()
    g['missed'] = o.count('WATCH missed')
    if g['error']:
        say('!! 出错', m, seed, o[max(0, o.find('BRAIN ERROR')) :][:300])
    X = [rows(f'{d}/log/team{t}.rows.csv') for t in (0, 1)]
    C = [choices(f'{d}/log/team{t}.buys') for t in (0, 1)]
    g['deeds'] = deeds(d + '/log', C)
    tale = (
        ''.join(
            open(os.path.join(d, 'log', x)).read() for x in sorted(os.listdir(d + '/log')) if x.endswith(f'team{side}-复盘.txt')
        )
        if os.path.isdir(d + '/log')
        else ''
    )
    shutil.rmtree(a.work, ignore_errors=True)
    g['who'] = [os.path.basename(w) for w in who]
    g.pop('dir', None)
    return g, X, C, tale


def many(jobs, early=0):
    """early=4：练习时一方家底是对方 4 倍满一分钟就算赢，不看收尾；考试一律打到底"""
    import arena

    arena.crew.start(A.jobs)  # 别的电脑来帮忙时，一起分着打
    with ThreadPoolExecutor(64) as ex:
        return list(ex.map(lambda j: game(j, 0 if '' in j[3] else early), jobs))  # 对原版的局打到底，不然学不会收尾


def imitate(net, D, G, epochs=40):
    r = np.random.default_rng(3)
    gs = np.unique(G)
    val = np.isin(G, r.choice(gs, max(1, len(gs) // 8), replace=False))
    tr, va = np.where(~val)[0], np.where(val)[0]
    best = (9e9, None)
    last = 0
    if len(va) > 12000:
        va = r.choice(va, 12000, replace=False)

    def test():
        l = t1 = t3 = 0
        for k in range(0, len(va), 2000):
            X, o, st, y = D.batch(va[k : k + 2000])
            q = net.go(X)
            p = soft(q, o, st)
            l -= np.log(p[y] + 1e-9).sum()
            rank = np.add.reduceat((q > q[y][o]).astype(int), st)
            t1 += (rank < 1).sum()
            t3 += (rank < 3).sum()
        return l / len(va), t1 / len(va), t3 / len(va)

    for ep in range(epochs):
        r.shuffle(tr)
        for k in range(0, len(tr), 256):
            i = tr[k : k + 256]
            X, o, st, y = D.batch(i)
            p = soft(net.go(X), o, st)
            p[y] -= 1
            net.back(p * D.w[i][o] / len(i), 0.002 if ep < 10 else 0.0007)
        q = test()
        if q[0] < best[0] - 5e-4:
            best = (*q, net.copy())
            last = ep
        elif ep - last > 4:
            break
    n = best[-1]
    n.rest()
    say(
        f'  模仿：{len(tr)} 次选择（平均 {D.n.mean():.0f} 选 1），没见过的局里猜中老师 {100 * best[1]:.0f}%，前三猜中 {100 * best[2]:.0f}%；瞎猜 {100 * (1 / D.n).mean():.0f}%'
    )
    return n


def practise(net, old, D, adv, unit, lr, epochs=8):
    """PPO：每次只改一点；离上一版太远就停；鼓励多样"""
    r = np.random.default_rng(R.randrange(1 << 30))
    p0 = odds(old, D)
    adv = np.clip((adv - adv.mean()) / (adv.std() + 1e-6), -3, 3) + A.credit * unit
    net.rest()
    far = 0
    N = len(D.n)
    for ep in range(epochs):
        ids = r.permutation(N)
        kl = []
        for k in range(0, N, 1024):
            i = ids[k : k + 1024]
            X, o, st, y = D.batch(i)
            p = soft(net.go(X), o, st)
            ratio = p[y] / p0[i]
            a = adv[i]
            kl.append(np.mean(np.log(p0[i] / np.maximum(p[y], 1e-9))))
            use = np.where(a > 0, ratio < 1.2, ratio > 0.8)
            g = -(a * ratio * use) / len(i)
            d = -p * g[o]
            d[y] += g
            lp = np.log(p + 1e-9)
            ent = -np.add.reduceat(p * lp, st)
            d += A.curious * p * (lp + ent[o]) / len(i)
            net.back(d, lr)
        far = float(np.mean(kl))
        if far > A.step:
            break
    X, o, st, y = D.batch(ids[:4000])
    p = soft(net.go(X), o, st)
    say(
        f'  练习：{N} 次选择，过 {ep + 1} 遍，改动 {far:.3f}；平均还在认真考虑 {np.exp(-np.add.reduceat(p * np.log(p + 1e-9), st)).mean():.1f} 种选择'
    )
    return net


# ---------- 考试 ----------
def exam(f, seeds, level, foe='', heat=1.0, quiet=False):
    import arena

    r = many([(m, s, side, [f, foe] if side == 0 else [foe, f], level, heat) for s in seeds for m in NAMES for side in (0, 1)])
    w = sum(g.get('result') == 'win' for g, *_ in r)
    l = sum(g.get('result') == 'loss' for g, *_ in r)
    lo, hi = arena.wilson(w, len(r))
    what = '手写规则' if foe else f"原版 {['1.0', '1.4', '1.8'][level]} 倍"
    say(f'  考试 对{what}：胜 {w} 负 {l} 平 {len(r) - w - l}，{100 * w / len(r):.0f}%（{100 * lo:.0f}–{100 * hi:.0f}）')
    n = {}
    for *_, tale in r:
        for line in tale.split('\n'):
            if '这一分钟买了：' in line:
                for q in line.split('买了：')[1].split('，'):
                    k, _, c = q.partition('×')
                    n[k] = n.get(k, 0) + int(c or 1)
    if not quiet:
        say('    每局买：' + '，'.join(f'{k} {v / len(r):.1f}' for k, v in sorted(n.items(), key=lambda q: -q[1])[:20]))
    return r, (w + 0.5 * (len(r) - w - l)) / len(r)


def bend(f, seeds):
    """应变考试：同一张图、同一个开局，对手从头用 5 种不同打法。看赢多少，也看她的花法有没有跟着变（要明显大于运气）"""
    foe = os.path.abspath(A.foe)
    W = {m: m + ':0:9999' for m in ('air', 'sea', 'wall', 'hover', 'swarm')}
    W['运气'] = 'air:0:9999:2.9'
    J = [(w, m, s) for s in seeds for m in NAMES for w in W]
    r = many([(m, s, s % 2, (lambda a, b: [a, b] if s % 2 == 0 else [b, a])(f, foe + '@' + W[w]), 0, 1) for w, m, s in J])
    P, V = {w: {} for w in W}, {w: [] for w in W}
    for (w, m, s), (g, *_) in zip(J, r):
        V[w].append({'win': 1, 'loss': 0}.get(g.get('result'), 0.5))
        for _, ty, cost, born, *_ in g['deeds'][s % 2]:
            if 120 <= born < 600:
                P[w][ty] = P[w].get(ty, 0) + cost
    far = lambda a, b: (
        50 * sum(abs(a.get(k, 0) / max(1, sum(a.values())) - b.get(k, 0) / max(1, sum(b.values()))) for k in {*a, *b})
    )
    T = [w for w in W if w != '运气']
    d = [far(P[a], P[b]) for i, a in enumerate(T) for b in T[:i]]
    v = np.mean([np.mean(V[w]) for w in T])
    top = [
        max(q, key=q.get)
        for q in (
            {ty: sum(c for _, t2, c, *_ in g['deeds'][s % 2] if t2 == ty) for _, ty, *_ in g['deeds'][s % 2]}
            for (w, m, s), (g, *_) in zip(J, r)
        )
        if q
    ]
    main = max(set(top), key=top.count)
    say(
        '  应变考试：'
        + '，'.join(f'对{w} {100 * np.mean(V[w]):.0f}%' for w in T)
        + f'，平均 {100 * v:.0f}%；花法差别 {np.mean(d):.0f}%（运气 {far(P["air"], P["运气"]):.0f}%）；最常见主力 {main} 占 {100 * top.count(main) / len(top):.0f}% 的局'
    )
    return v


def habits(data, mine):
    """实战里看人下菜：对不同的偏科对手，打仗的钱花在哪、每花 1 块打掉多少"""
    for m in MANIA:
        n = np.zeros(6)
        for g, X, ch, _ in data:
            for t in (0, 1):
                if g['who'][t] == mine and g['who'][1 - t].endswith('@' + m):
                    for row, ty, cost, _, dead, v in g['deeds'][t]:
                        f = ch[t][row][4][ch[t][row][1]]
                        if fights(f):
                            n += cost * np.array(
                                [
                                    1,
                                    f[24] > 0 and f[20] > 0 or f[15] > 0,
                                    f[14] > 0,
                                    f[23] > 0 and f[4] > 90 and not f[20],
                                    f[20] > 0,
                                    0,
                                ]
                            )
                            n[5] += v
        if n[0]:
            say(
                f'    对 {m:5}：防空机和防空塔 {100 * n[1] / n[0]:.0f}%  炮塔 {100 * n[2] / n[0]:.0f}%  重型地面 {100 * n[3] / n[0]:.0f}%  飞机 {100 * n[4] / n[0]:.0f}%  每花 1 块打掉 {n[5] / n[0]:.2f}'
            )


def turn():
    """陪练中途变招：先一门心思出一种，2 到 5 分钟时突然换另一种"""
    a, b = R.sample(MANIA, 2)
    t = R.randrange(120, 301, 30)
    return f'{a}:0:{t}+{b}:{t}:9999'


def dare():
    """练习时偶尔让她前几分钟多试一类兵，轻轻推一下，不强迫；考试和正式对局没有"""
    t = R.randrange(60, 301, 30)
    return f"@{R.choice(MANIA + ['aa', 'eco'])}:{t}:{t + R.randrange(120, 301, 30)}{TRY}"


def turns(data, mine):
    """对方变招一分钟以后，我方打仗的钱花在哪"""
    for m in MANIA:
        n = np.zeros(6)
        for g, X, ch, _ in data:
            for t in (0, 1):
                w = g['who'][1 - t]
                if g['who'][t] == mine and '+' + m + ':' in w:
                    at = int(w.rsplit(':', 2)[1]) + 60
                    for row, ty, cost, _, dead, v in g['deeds'][t]:
                        f = ch[t][row][4][ch[t][row][1]]
                        if ch[t][row][0] > at and fights(f):
                            n += cost * np.array(
                                [
                                    1,
                                    f[24] > 0 and f[20] > 0 or f[15] > 0,
                                    f[14] > 0,
                                    f[23] > 0 and f[4] > 90 and not f[20],
                                    f[20] > 0,
                                    0,
                                ]
                            )
                            n[5] += v
        if n[0]:
            say(
                f'    变成 {m:5}后：防空机和防空塔 {100 * n[1] / n[0]:.0f}%  炮塔 {100 * n[2] / n[0]:.0f}%  重型地面 {100 * n[3] / n[0]:.0f}%  飞机 {100 * n[4] / n[0]:.0f}%  每花 1 块打掉 {n[5] / n[0]:.2f}'
            )


def nimble(net, r):
    """会不会变：同一个局面，只改“看到的敌人”，选择跟着变多少"""
    C = [c for g, X, ch, _ in r for c in ch[g['side']] if 200 < c[0] < 1200]
    C = [C[i] for i in np.random.default_rng(1).permutation(len(C))[:3000]]
    D = Pile(C)
    D.x = D.x.copy()
    X, o, st, y = D.batch(np.arange(len(C)))
    f = X[:, S:]
    aa = (f[:, 24] > 0) | (f[:, 15] > 0)
    wall = f[:, 14] > 0
    lg = lambda v: np.log(1 + v / 500)

    def seen(land, air, tur):
        Z = X.copy()
        Z[:, 14] = lg(land + air)
        Z[:, 15] = lg(air)
        Z[:, 17] = lg(tur)
        return soft(net.go(Z), o, st)

    share = lambda p, k: 100 * np.add.reduceat(p * k, st).mean()
    a, b, c = seen(4000, 0, 0), seen(0, 4000, 0), seen(500, 0, 4000)
    far = (f[:, 25] > 1.25) & (f[:, 23] > 0)
    say(
        f'  随机应变：对方出陆军→出空军，买能防空的 {share(a, aa):.0f}%→{share(b, aa):.0f}%；对方出陆军→堆炮塔，买远程的 {share(a, far):.0f}%→{share(c, far):.0f}%；选择整体变了 {50 * np.add.reduceat(np.abs(a - b), st).mean():.0f}% / {50 * np.add.reduceat(np.abs(a - c), st).mean():.0f}%'
    )


if __name__ == '__main__':
    os.makedirs(OUT, exist_ok=True)
    frozen = tempfile.mkdtemp(prefix='rwb-build-', dir='/tmp')
    shutil.copy(P + '/build/rw-brain-agent.jar', frozen)
    shutil.copytree(P + '/build/arena', frozen + '/arena')
    os.environ['RW_BUILD'] = frozen
    import arena

    NAMES = arena.names(A.maps)
    seed = 30001
    try:
        f0 = OUT + '/大脑0'

        def grade(f, net, sd):
            r, a = exam(f, sd, 2)
            _, b = exam(f, sd, 0, 'rules:', quiet=True)
            c = bend(f, list(sd)[:2]) if A.foe else (a + b) / 2
            nimble(net, r)
            return (a + b + c) / 3, r

        if A.start and not os.path.exists(f0 + '.pkl'):
            net = wide(pickle.load(open(A.start + '.pkl', 'rb'))[0])
            net.save(f0 + '.buy')
            pickle.dump((net, None), open(f0 + '.pkl', 'wb'))
            say('从', A.start, '接着练')
            pickle.dump(grade(f0 + '.buy', net, range(9000, 9000 + A.eval))[0], open(f0 + '.分', 'wb'))
        if not os.path.exists(f0 + '.pkl'):
            t = time.time()
            jobs = []
            for k in range(A.teach):
                side = k // 2 % 2
                foe = R.choice(['', '', 'rules:' + style()])
                me = 'rules:' + style()
                jobs.append(
                    (
                        NAMES[k % len(NAMES)],
                        seed + k // len(NAMES),
                        side,
                        [me, foe] if side == 0 else [foe, me],
                        R.choice([0, 1, 1, 2]) if foe == '' else 0,
                        1,
                    )
                )
            data = many(jobs)
            C, G = [], []
            for n, (g, X, ch, _) in enumerate(data):
                for t2 in (0, 1):
                    if (
                        g['who'][t2].startswith('rules')
                        and g.get('result') in ('win', 'loss')
                        and (g['result'] == 'win') == (g['side'] == t2)
                    ):
                        C += ch[t2]
                        G += [n] * len(ch[t2])
            won = [g for g, *_ in data if '' in g['who']]
            say(
                f"上课：{len(data)} 局，{time.time() - t:.0f} 秒；出错 {sum(g['error'] for g, *_ in data)}；各种风格的老师对原版赢 {sum(g.get('result') == 'win' for g in won)}/{len(won)}；没对上的下单 {sum(g['missed'] for g, *_ in data)}"
            )
            D = Pile(C)
            net = Net(S + F, [128, 64])
            scale(net, D)
            net = imitate(net, D, np.array(G))
            net.save(f0 + '.buy')
            pickle.dump((net, None), open(f0 + '.pkl', 'wb'))
            a, r = grade(f0 + '.buy', net, range(9000, 9000 + A.eval))
            pickle.dump(a, open(f0 + '.分', 'wb'))
            open(f0 + '例子.txt', 'w').write(
                '\n\n'.join(
                    f"{g['map']} 种子{g['seed']} {g.get('result')} {g.get('minutes', 0):.0f}分\n{tale}" for g, *_, tale in r[:6]
                )
            )
        net, _ = pickle.load(open(f0 + '.pkl', 'rb'))
        best, score, lr = 0, pickle.load(open(f0 + '.分', 'rb')), A.lr
        seed += A.teach
        old_data = []
        for n, N in enumerate(map(int, A.games.split(',')), 1):
            f = f'{OUT}/大脑{n}'
            cur = f'{OUT}/大脑{best}.buy'
            if os.path.exists(f + '.pkl'):
                q, s2, ok = pickle.load(open(f + '.pkl', 'rb'))
                q = wide(q)
                if ok:
                    net, best, score = q, n, s2
                else:
                    lr *= 0.6
                seed += N
                continue
            t = time.time()
            jobs = []
            for k in range(N):
                kind = R.choices('自规原偏', (list(map(float, A.mix.split(','))) + [0])[:4])[0]
                side = k // 2 % 2
                foe = {
                    '自': R.choice([cur, cur, f'{OUT}/大脑{R.randrange(best + 1)}.buy']),
                    '规': 'rules:' + style(),
                    '原': '',
                    '偏': cur + '@' + (turn() if R.random() < 0.5 else R.choice(MANIA)),
                }[kind]
                jobs.append(
                    (
                        NAMES[k % len(NAMES)],
                        seed + k // len(NAMES),
                        side,
                        (lambda me: [me, foe] if side == 0 else [foe, me])(cur + (dare() if R.random() < A.dare else '')),
                        R.choice([0, 1, 2, 2]) if kind == '原' else 0,
                        1,
                    )
                )
            seed += N
            data = many(jobs, 4)
            vs = lambda w: [g for g, *_ in data if any(x.startswith(w) if w else x == '' for x in g['who'])]
            won = lambda L: f"{sum(g.get('result') == 'win' for g in L)}/{len(L)}"
            say(
                f"\n第 {n} 轮（从大脑{best}出发）：{N} 局，{time.time() - t:.0f} 秒；出错 {sum(g['error'] for g, *_ in data)}；练习时对原版 {won(vs(''))}，对规则 {won(vs('rules'))}"
            )
            say(
                '  对偏科的：'
                + '，'.join(f"{m} {won([g for g, *_ in data if any(x.endswith('@' + m) for x in g['who'])])}" for m in MANIA)
                + f"，中途变招 {won([g for g, *_ in data if any('+' in x for x in g['who'])])}"
                + '；'
                + arena.crew.helped()
            )
            slim = [(g, X, [[], []], '') for g, X, _, _ in data]
            old_data = (old_data + slim)[-3000:]
            ref = judge(old_data)
            C, adv, G, W = gains(data, ref, f'大脑{best}.buy')
            D = Pile(C)
            new = practise(net.copy(), net, D, adv, credit(C, W, G), lr)
            habits(data, f'大脑{best}.buy')
            turns(data, f'大脑{best}.buy')
            new.save(f + '.buy')
            sd = range(9000 + 10 * n, 9000 + 10 * n + A.eval)
            s2, _ = grade(f + '.buy', new, sd)
            ok = s2 > score - 0.06
            say(f'  总分 {100 * s2:.0f}（之前 {100 * score:.0f}）' + ('，留下' if ok else '，变差了，退回'))
            pickle.dump((new, s2, ok), open(f + '.pkl', 'wb'))
            if ok:
                net, best, score = new, n, (score + s2) / 2 if s2 < score else s2
            else:
                lr *= 0.6
        f = f'{OUT}/大脑{best}.buy'
        say(f'\n最后留下大脑{best}，换全新种子：')
        [exam(f, range(9500 + 50 * q, 9504 + 50 * q), q) for q in (0, 1, 2)]
        exam(f, range(9700, 9704), 0, 'rules:')
    finally:
        shutil.rmtree(frozen, ignore_errors=True)
