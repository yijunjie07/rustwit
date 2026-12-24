#!/usr/bin/env python3
"""找打法：初赛所有候选打同一批局，可以再繁殖几代，决赛换新种子只留前几名。结果写到 --out。
--versus '' 是“找茬”：对手换成默认打法的新大脑，专找能打赢它的办法。
用法：bench/train.py --out 目录 [--random 14] [--level 2] [--first 501] [--final 5] [--jobs 7] [--rng 1]"""

import argparse, json, os, random, shutil, sys, tempfile, time
from concurrent.futures import ThreadPoolExecutor

P = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ap = argparse.ArgumentParser()
ap.add_argument('--out', required=True)
ap.add_argument('--random', type=int, default=14)
ap.add_argument('--level', type=int, default=2)
ap.add_argument('--first', type=int, default=501)
ap.add_argument('--final', type=int, default=5)
ap.add_argument('--jobs', type=int, default=7)
ap.add_argument('--rng', type=int, default=1)
ap.add_argument('--versus')
ap.add_argument('--gens', type=int, default=0, help='初赛后再繁殖几代')
ap.add_argument('--children', type=int, default=10)
ap.add_argument('--maps', default='[')
A = ap.parse_args()
os.makedirs(A.out, exist_ok=True)
frozen = tempfile.mkdtemp(prefix='rwt-build-', dir='/tmp')
shutil.copy(P + '/build/rw-brain-agent.jar', frozen)
shutil.copytree(P + '/build/arena', frozen + '/arena')
os.environ['RW_BUILD'] = frozen
sys.path.insert(0, P + '/bench')
import arena

# 基因：(默认, 最小, 最大)
G = dict(
    workersEarly=(2, 2, 4),
    workersMax=(5, 3, 8),
    factoryAt=(2, 1, 4),
    factory2At=(5, 3, 8),
    factoryMoney=(2400, 1200, 3500),
    factoryMax=(6, 3, 9),
    airEvery=(3, 1, 4),
    upgradeAt=(4, 2, 6),
    mineUpgrade=(5, 2, 9),
    factoryUpgrade=(8, 3, 10),
    t3Power=(6000, 3000, 12000),
    t3Ratio=(1.2, 0.8, 1.8),
    saveShare=(0.4, 0.1, 1),
    saveArmy=(1500, 500, 3000),
    heavy=(10, 5, 12),
    light=(5, 2, 10),
    hover=(3.5, 2, 9),
    artillery=(3, 2, 9),
    artilleryShare=(0.25, 0.1, 0.6),
    artilleryAt=(2000, 1000, 5000),
    firstWave=(2400, 1000, 6000),
    waveStep=(900, 200, 1500),
    waveRatio=(1.25, 0.9, 1.8),
    retreat=(1.35, 1, 1.8),
    guard=(0.8, 0.5, 1.2),
    join=(1600, 800, 3000),
    wing=(2400, 1200, 4800),
    wingRisk=(0.45, 0.25, 0.8),
    raid=(0, 0, 0.4),
    raidSize=(4, 2, 7),
    feint=(0, 0, 1),
    proxy=(0, 0, 6),
    swap=(0, 0, 1.5),
    bait=(0, 0, 1),
)
C = {
    '默认': {},
    '断矿骚扰': dict(raid=0.25, raidSize=4, light=6),
    '佯攻主攻': dict(raid=0.2, raidSize=4, feint=1, light=6),
    '快攻': dict(factoryAt=1, factory2At=3, firstWave=1200, waveStep=500, light=9, factoryUpgrade=4),
    '爆矿': dict(workersEarly=3, workersMax=7, factoryAt=3, upgradeAt=3, mineUpgrade=9, firstWave=4500),
    '换家': dict(swap=1),
    '假撤退': dict(bait=0.3),
    '偷建': dict(proxy=2.5),
    '老六全套': dict(proxy=2.5, raid=0.15, swap=1.1, bait=0.4, light=6),
    '空军': dict(airEvery=1, wing=3600, factoryMax=8),
    '火炮推进': dict(artillery=8, artilleryShare=0.5, artilleryAt=1200, firstWave=4000),
}
R = random.Random(A.rng)
for k in range(A.random):
    g = {}
    for n in R.sample(list(G), 8):
        d, lo, hi = G[n]
        g[n] = round(min(hi, max(lo, d + R.gauss(0, 0.35) * (hi - lo))), 2)
    C[f'随机{k + 1}'] = g
names = [
    m
    for m in sorted(os.listdir(arena.MAPS))
    if m.startswith('[p2]') and m.endswith('.tmx') and any(q in m for q in A.maps.split(','))
]


def run(title, who, seeds):
    jobs = []
    for i, c in enumerate(who):
        a = argparse.Namespace(
            work=tempfile.mkdtemp(prefix='rwt-', dir='/tmp'),
            min=30,
            versus=A.versus,
            plan=','.join(f'{k}={v}' for k, v in C[c].items()),
        )
        jobs += [(c, (m, s, side, A.level, a)) for s in seeds for m in names for side in (0, 1)]
    t = time.time()
    res = {c: [] for c in who}
    # 同一局的各个候选挨着跑，电脑忙闲对大家一样
    jobs.sort(key=lambda j: (j[1][1], j[1][0], j[1][2]))

    def one(j):
        g = arena.play(j[1])
        shutil.rmtree(g.pop('dir'))
        g.pop('stat', None)
        return j[0], g

    with ThreadPoolExecutor(A.jobs) as ex:
        for c, g in ex.map(one, jobs):
            res[c].append(g)
    for c in who:
        shutil.rmtree(next(j[1][4].work for j in jobs if j[0] == c), ignore_errors=True)
    n = len(seeds) * len(names) * 2
    W = lambda c: sum(g.get('result') == 'win' for g in res[c])
    Ls = lambda c: sum(g.get('result') == 'loss' for g in res[c])
    order = sorted(who, key=lambda c: Ls(c) - W(c))
    print(f'\n## {title}：每种 {n} 局，共 {len(jobs)} 局，{time.time() - t:.0f} 秒', flush=True)
    for c in order:
        lo, hi = arena.wilson(W(c), n)
        mins = sorted(g['minutes'] for g in res[c] if g.get('result') == 'win')
        print(
            f"{c:8} 胜 {W(c):3} 负 {Ls(c):3} 平 {n - W(c) - Ls(c):3} 错 {sum(g['error'] for g in res[c])}  {100 * W(c) / n:.0f}%（{100 * lo:.0f}–{100 * hi:.0f}）赢局中位 {mins[len(mins) // 2] if mins else 0:.0f} 分  {C[c]}",
            flush=True,
        )
    json.dump(dict(plans={c: C[c] for c in who}, games=res), open(f'{A.out}/{title}.json', 'w'), ensure_ascii=False)
    return order


try:
    o = run('初赛', list(C), [A.first])
    for n in range(A.gens):  # 留下前几名，互相取长补短再小改一点；每代换新种子
        top = o[:5]
        for k in range(A.children):
            x, y = R.sample(top, 2)
            g = {q: C[R.choice([x, y])].get(q, G[q][0]) for q in set(C[x]) | set(C[y])}
            for q in R.sample(list(G), 3):
                d, lo, hi = G[q]
                g[q] = round(min(hi, max(lo, g.get(q, d) + R.gauss(0, 0.25) * (hi - lo))), 2)
            C[f'{n + 1}代{k + 1}'] = {q: v for q, v in g.items() if v != G[q][0]}
        o = run(f'第{n + 1}代', top + [f'{n + 1}代{k + 1}' for k in range(A.children)], [A.first + 10 * (n + 1)])
    final = o[: A.final] + ([] if '默认' in o[: A.final] else ['默认'])
    run('复赛', final, [A.first + 100, A.first + 101])
finally:
    shutil.rmtree(frozen)
