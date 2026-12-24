#!/usr/bin/env python3
"""三把尺子：运营、随机应变、出其不意。不看输赢，看她到底是怎么打的。
用法：bench/ruler.py 对手.guess 名字=大脑.buy 名字=rules: …"""

import sys, os, collections, itertools

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
B = sys.argv[2:]
G = os.path.abspath(sys.argv[1])
sys.argv = sys.argv[:1]
import numpy as np, school, arena

school.A.guess = G
school.A.jobs = int(os.environ.get('JOBS', 10))
school.A.min = 25
N = [
    m
    for m in sorted(os.listdir(arena.MAPS))
    if m.startswith('[p2]') and m.endswith('.tmx') and any(q in m for q in school.A.maps.split(','))
]
B = [(n, f if f.startswith('rules') else os.path.abspath(f)) for n, _, f in (b.partition('=') for b in B)]
foe = next(f for _, f in B if not f.startswith('rules'))
seat = lambda me, him, side: [me, him] if side == 0 else [him, me]
T = ['air', 'sea', 'wall', 'hover', 'swarm']
W = {t: f'swarm:0:420+{t}:420:9999' for t in T}
W['swarm'] = 'swarm:0:9999'
W['air2'] = 'swarm:0:420+air:420:9999:2.9'
W['wall2'] = 'swarm:0:420+wall:420:9999:2.9'  # 后两个几乎一样，只用来量“运气造成的差别”
J = [('量', n, m, (m, s, side, seat(f, '', side), 1, 1)) for n, f in B for m in N for s in (14000, 14001) for side in (0, 1)] + [
    ('变', n, w, (m, s, 0, [f, foe + '@' + W[w]], 0, 1)) for n, f in B for w in W for m in N for s in (14100, 14101)
]
R = list(zip(J, school.many([j[-1] for j in J])))


def spend(g, a=0, b=9999):
    c = collections.Counter()
    for _, ty, cost, born, *_ in g['deeds'][g['side']]:
        if a <= born < b:
            c[ty] += cost
    return c


def far(a, b):
    x, y = sum(a.values()), sum(b.values())
    return 0.5 * sum(abs(a[k] / x - b[k] / y) for k in {*a, *b}) if x and y else np.nan


print('出错', sum(r[0]['error'] for _, r in R))
for n, f in B:
    Q = [(j, r) for j, r in R if j[1] == n and j[0] == '量']
    res = collections.Counter(r[0]['result'] for _, r in Q)
    print(f'\n== {n}：对 1.4 倍原版 {dict(res)}')
    for a in (300, 600, 900):
        C = [c for _, (g, X, ch, _) in Q for c in ch[g['side']] if a - 60 <= c[0] < a + 60]
        if C:
            S = np.array([c[3] for c in C]) / 100
            cash = 500 * (np.exp(S[:, 35]) - 1)
            print(
                f'  运营 {a // 60:2}分：每秒收入（相对值） {S[:, 28].mean():.2f}  手里压着的钱 中位 {np.median(cash):.0f}，压着 3000 以上的时候 {100 * (cash > 3000).mean():.0f}%  闲着的工厂 {S[:, 34].mean():.1f}'
            )
    D = [(j[2], spend(r[0])) for j, r in Q]
    top = [c.most_common(1)[0] for _, c in D if c]
    print(
        f'  主力兵种：{dict(collections.Counter(t for t, _ in top).most_common(5))}；主力占打仗花费 {100 * np.mean([v / sum(c.values()) for (t, v), (_, c) in zip(top, [d for d in D if d[1]])]):.0f}%'
    )
    print(
        f'  同一张图、不同对局，花法差别 {100 * np.nanmean([far(a, b) for (m, a), (k, b) in itertools.combinations(D, 2) if m == k]):.0f}%'
    )
    P = {
        w: sum((spend(r[0], 480, 1100) for j, r in R if j[0] == '变' and j[1] == n and j[2] == w), collections.Counter())
        for w in W
    }
    real = {(a, b): far(P[a], P[b]) for a, b in itertools.combinations(T, 2)}
    luck = [far(P['air'], P['air2']), far(P['wall'], P['wall2'])]
    print(
        f'  应变：对手 7 分钟时变招，变法不同，她的花法差别 {100 * np.mean(list(real.values())):.0f}%；光靠运气就有 {100 * np.mean(luck):.0f}%'
    )
    for w in T:
        r = [r[0]['result'] for j, r in R if j[0] == '变' and j[1] == n and j[2] == w]
        s = sum(P[w].values())
        print(
            f"    变 {w:5}：{r.count('win')}胜{r.count('loss')}负{r.count('draw')}平  "
            + '，'.join(f'{k} {100 * v / s:.0f}%' for k, v in P[w].most_common(6))
        )
