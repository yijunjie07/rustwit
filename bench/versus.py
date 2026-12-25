#!/usr/bin/env python3
"""一批性子各和同一个对手打，题完全一样，所以能一题一题地比。每局都存，断了用同一条命令接着打。
用法：RW_BUILD=…/build bench/versus.py 目录 --whims 性子.npz [--only 名字,名字] [--foe 名字] --first 140000 --seeds 12 [--cloud inf]
性子.npz：名字 → 237 个数（买兵 3×41，指挥 3×38）；全是 0 就是原来的她。不写 --foe，对手就是原来的她"""

import argparse, fcntl, json, os, sys, threading, time

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np

import arena, cloud, foster, general


def load(box):
    """{(名字, 图, 种子, 出生点): 得分}"""
    R = {}
    if os.path.exists(box):
        for l in open(box):
            if l.endswith('\n'):
                *k, v = json.loads(l)
                R[tuple(k)] = v
    return R


def fight(out, W, first, seeds, foe=None, jobs=4, brain=None):
    """W：{名字: 性子}。返回全部成绩（包括以前打过的）"""
    os.makedirs(out, exist_ok=True)
    hold = open(out + '/锁', 'a')
    try:
        fcntl.flock(hold, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        sys.exit('!! 已经有一份在跑了')
    box, lock, brain = out + '/对局.jsonl', threading.Lock(), brain or general.BRAIN
    R, she = load(box), (brain, foe)
    J = [(q, m, s, t) for s in range(first, first + seeds) for m in arena.names() for q in W for t in (0, 1)]

    def play(j):
        q, m, s, t = j
        me = (brain, W[q])
        r = foster.play((m, s, [me, she] if t == 0 else [she, me], 0.3, (0, 0)))
        if not r['error']:
            v = 0.5 if r['result'] == 'draw' else float((r['result'] == 'win') == (t == 0))
            with lock:
                R[j] = v
                with open(box, 'a') as f:
                    f.write(json.dumps([*j, v], ensure_ascii=False) + '\n')

    general.many([j for j in J if j not in R], jobs, play)
    return {j: R[j] for j in J if j in R}


def tell(R, base=None):
    """每个性子的得分；base：再和这一个同题比"""
    r = []
    for q in dict.fromkeys(k[0] for k in R):
        G = {k[1:]: v for k, v in R.items() if k[0] == q}
        v = np.array(list(G.values()))
        x = f'{q}：{len(v)} 局，得分 {100 * v.mean():.1f}% ±{196 * v.std() / len(v) ** 0.5:.1f}'
        if base and q != base:
            d = np.array([G[k] - R[(base, *k)] for k in G if (base, *k) in R])
            if len(d):
                x += f'；比“{base}” {100 * d.mean():+.1f} ±{196 * d.std() / len(d) ** 0.5:.1f}（同题 {len(d)}）'
        r.append(x)
    return r


def main():
    p = argparse.ArgumentParser()
    p.add_argument('out')
    p.add_argument('--whims', required=True)
    p.add_argument('--only')
    p.add_argument('--foe')
    p.add_argument('--base', help='同题比的那一个')
    p.add_argument('--first', type=int, required=True)
    p.add_argument('--seeds', type=int, default=12)
    p.add_argument('--jobs', type=int, default=4)
    p.add_argument('--cloud', type=float, default=0)
    a = p.parse_args()
    z = np.load(a.whims)
    W = {q: z[q] for q in (a.only.split(',') if a.only else z.files)}
    if a.cloud:
        cloud.SKIP += ['*.buys', '*.fields', '*.grounds', '*.orders', '*.done.csv', '*deeds.csv']
        cloud.start(a.cloud)
    t0 = time.time()
    L = tell(fight(a.out, W, a.first, a.seeds, z[a.foe] if a.foe else None, a.jobs), a.base)
    with open(a.out + '/结果.txt', 'a') as f:
        for x in L:
            print(x, file=f)
            print(x, flush=True)
    print(f'{time.time() - t0:.0f} 秒', flush=True)


if __name__ == '__main__':
    main()
