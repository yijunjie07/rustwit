#!/usr/bin/env python3
"""对账：大脑记下的购买，和游戏里真正造出来的东西一样多吗？用法：bench/ledger.py random|权重文件"""

import argparse, collections, os, re, sys, tempfile, glob

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import arena
from concurrent.futures import ThreadPoolExecutor

mind = sys.argv[1] if sys.argv[1] == 'random' else os.path.abspath(sys.argv[1])


def go(j):
    m, side = j
    a = argparse.Namespace(work=tempfile.mkdtemp(prefix='rwk-', dir='/tmp'), min=15, plan='')
    a.extra = lambda s: ['-Drwbrain.rows=true', f'-Drwbrain.mind.{s}=fixed', f'-Drwbrain.buy.{s}={mind}']
    g = arena.play((m, 77, side, 0, a))
    o = open(g['dir'] + '/out.txt', errors='replace').read()
    said, real = collections.Counter(), collections.Counter()
    for f in glob.glob(g['dir'] + f'/log/*team{side}-复盘.txt'):
        for l in open(f):
            if '买了：' in l:
                for q in l.strip().split('买了：')[1].split('，'):
                    k, _, c = q.partition('×')
                    said[k.replace('·前线', '')] += int(c or 1)
    for t, n, c, kind, born, dead in g.get('stat', []):
        if t == side:
            real[n] += born
    return said, real, 'BRAIN ERROR' in o, g.get('result')


J = [
    (m, s)
    for m in sorted(os.listdir(arena.MAPS))
    if m.startswith('[p2]') and m.endswith('.tmx') and any(q in m for q in ('Lake', 'Big Is', 'Ice', 'Dire'))
    for s in (0, 1)
]
S, T = collections.Counter(), collections.Counter()
with ThreadPoolExecutor(8) as ex:
    R = list(ex.map(go, J))
for a, b, *_ in R:
    S += a
    T += b
print('出错', sum(r[2] for r in R), ' 战绩', collections.Counter(r[3] for r in R))
print(f"{'':28}记账  真造")
for k in sorted(set(S) | set(T), key=lambda k: -S[k]):
    if S[k] + T[k] >= 6 and not k.startswith('升') and not k.endswith('+'):
        print(f'{k:28}{S[k]:4} {T[k]:5}', '' if abs(S[k] - T[k]) <= max(4, 0.25 * S[k]) else '  <- 对不上')
print('升级', {k: v for k, v in S.most_common() if k.startswith('升') or k.endswith('+')})
