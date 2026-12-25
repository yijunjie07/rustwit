#!/usr/bin/env python3
"""侦察值多少？一边开局就全知道对手有什么兵（或全不知道），另一边是平常的她。只做实验，App 里没有这个开关。
用法：RW_BUILD=…/build bench/knows.py 输出.txt [--seeds 23] [--cloud 核时]"""

import argparse, os, sys, time

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np

import arena, cloud, foster, general

p = argparse.ArgumentParser()
p.add_argument('out')
p.add_argument('--seeds', type=int, default=23)
p.add_argument('--jobs', type=int, default=4)
p.add_argument('--cloud', type=float, default=0)
a = p.parse_args()
if a.cloud:
    cloud.SKIP += ['*.buys', '*.fields', '*.grounds', '*.done.csv', '*deeds.csv']
    cloud.start(a.cloud)
me, t0 = (general.BRAIN, None), time.time()
for what, name in (('all', '全知道'), ('nothing', '全不知道')):
    J = [
        (m, 150000 + s, [me, me], 0.3, (0, 0), [f'-Drwbrain.knows.{t}={what}'])
        for s in range(a.seeds)
        for m in arena.names()
        for t in (0, 1)
    ]
    R = general.many(J, a.jobs, foster.play)
    v = [
        0.5 if r['result'] == 'draw' else float((r['result'] == 'win') == (k % 2 == 0)) for k, r in enumerate(R) if not r['error']
    ]
    x = f'{name} 对 平常的她：{v.count(1.0)} 胜 {v.count(0.0)} 负 {v.count(0.5)} 平，得分 {100 * np.mean(v):.1f}% ±{196 * np.std(v) / len(v) ** 0.5:.1f}；出错 {len(R) - len(v)}；{time.time() - t0:.0f} 秒'
    print(x, flush=True)
    print(x, file=open(a.out, 'a'))
