#!/usr/bin/env python3
"""对手中途变成 5 种打法，我方用 8 种应对各打一遍：有没有“对症下药”这回事。用法：bench/answer.py 大脑.buy 对手.guess 输出.pkl [种子数]"""

import sys, os, collections, pickle

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
f, G, O = map(os.path.abspath, sys.argv[1:4])
K = int((sys.argv[4:] or [4])[0])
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
AT = int(os.environ.get('AT', 480))  # 我方从第几秒开始应对；早于 7 分钟时，对手从开局就是那种打法
T = {t: f'{t}:0:9999' if AT < 420 else f'swarm:0:420+{t}:420:9999' for t in ('air', 'sea', 'wall', 'hover')}
T['swarm'] = 'swarm:0:9999'
M = ['', 'air', 'sea', 'hover', 'guns', 'aa', 'wall', 'swarm', 'heavy', 'eco']
J = [
    (
        t,
        m,
        n,
        s,
        (
            n,
            s,
            s % 2,
            (lambda a, b: [a, b] if s % 2 == 0 else [b, a])(f + (f'@{m}:{AT}:9999' if m else ''), f + '@' + T[t]),
            0,
            1,
        ),
    )
    for s in range(15000, 15000 + K)
    for n in N
    for t in T
    for m in M
]
R = [(*j[:4], g.get('result'), g['error'], g['deeds']) for j, (g, *_) in zip(J, school.many([j[-1] for j in J]))]
pickle.dump(R, open(O, 'wb'))
print('局数', len(R), '出错', sum(r[5] for r in R))
P = {(t, m): [{'win': 1, 'loss': 0}.get(r[4], 0.5) for r in R if r[0] == t and r[1] == m] for t in T for m in M}
print('对手变成\\我方多买  ' + ' '.join(f'{m or "照常":>6}' for m in M))
for t in T:
    print(f'{t:>8}          ' + ' '.join(f'{100 * np.mean(P[t, m]):6.0f}' for m in M))
print(
    f'{"平均":>8}          ' + ' '.join(f'{100 * np.mean([np.mean(P[t, m]) for t in T]):6.0f}' for m in M),
    f'  每格误差约 ±{100 * 1.96 * 0.5 / np.sqrt(len(P["air", ""])):.0f}',
)
# 对症下药值多少：用一半种子挑最好的应对，在另一半上算，免得把运气当本事
h = lambda t, m, k: np.mean([{'win': 1, 'loss': 0}.get(r[4], 0.5) for r in R if r[0] == t and r[1] == m and r[3] % 4 // 2 == k])
a = b = c = 0
for k in (0, 1):
    one = max(M, key=lambda m: np.mean([h(t, m, k) for t in T]))
    for t in T:
        a += h(t, '', 1 - k) / 10
        b += h(t, one, 1 - k) / 10
        c += h(t, max(M, key=lambda m: h(t, m, k)), 1 - k) / 10
print(f'照常买 {100 * a:.0f}%；固定用一种最好的应对 {100 * b:.0f}%；看对手换应对 {100 * c:.0f}%')
