#!/usr/bin/env python3
"""侦察值多少？一边开局就全知道对手有什么兵（或全不知道），另一边是平常的她。只做实验，App 里没有这个开关。
每打完一局就存一局，断了再运行同一条命令就接着打。
用法：RW_BUILD=…/build bench/knows.py 文件夹 [--what all,nothing] [--seeds 23] [--cloud 核时]"""

import argparse, json, os, sys, threading, time

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np

import arena, cloud, foster, general

NAME = {'all': '全知道', 'nothing': '全不知道'}
p = argparse.ArgumentParser()
p.add_argument('out')
p.add_argument('--what', default='all,nothing')
p.add_argument('--seeds', type=int, default=23)
p.add_argument('--jobs', type=int, default=4)
p.add_argument('--cloud', type=float, default=0)
a = p.parse_args()
if a.cloud:
    cloud.SKIP += ['*.buys', '*.fields', '*.grounds', '*.done.csv', '*deeds.csv']
    cloud.start(a.cloud)
me, lock = (general.BRAIN, None), threading.Lock()
for what in a.what.split(','):
    box, t0 = f'{a.out}/{what}.jsonl', time.time()
    old = {}
    if os.path.exists(box):
        for x in open(box):
            if x.endswith('\n'):
                r = json.loads(x)
                old[r[0], r[1], r[2]] = r[3]
    J = [(m, 150000 + s, t) for s in range(a.seeds) for m in arena.names() for t in (0, 1)]

    def play(j):
        r = foster.play((j[0], j[1], [me, me], 0.3, (0, 0), [f'-Drwbrain.knows.{j[2]}={what}']))
        if not r['error']:
            v = 0.5 if r['result'] == 'draw' else float((r['result'] == 'win') == (j[2] == 0))
            with lock:
                old[j] = v
                with open(box, 'a') as f:
                    f.write(json.dumps([*j, v], ensure_ascii=False) + '\n')

    general.many([j for j in J if j not in old], a.jobs, play)
    v = [old[j] for j in J if j in old]
    x = f'{NAME[what]} 对 平常的她：{v.count(1.0)} 胜 {v.count(0.0)} 负 {v.count(0.5)} 平，得分 {100 * np.mean(v):.1f}% ±{196 * np.std(v) / len(v) ** 0.5:.1f}；没打成 {len(J) - len(v)}；{time.time() - t0:.0f} 秒'
    with open(a.out + '/结果.txt', 'a') as f:
        f.write(x + '\n')
    print(x, flush=True)
