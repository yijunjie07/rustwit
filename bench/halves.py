#!/usr/bin/env python3
"""一种性子弱在哪里？只留“造什么”的一半，或只留“怎么走”的一半，各和原来的她打。
题和 foster.py 的考试一样，所以能和 考0.pkl（两半都在）一题一题地比。每局都存，断了再运行就接着打。
用法：RW_BUILD=…/build bench/halves.py 输出文件夹 --from 养的文件夹 [--ids 340,374] [--seeds 23]"""

import argparse, fcntl, json, os, pickle, sys, threading, time

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np

import arena, foster, general

p = argparse.ArgumentParser()
p.add_argument('out')
p.add_argument('--from', dest='src', required=True)
p.add_argument('--ids', default='340,374')
p.add_argument('--seeds', type=int, default=23)
p.add_argument('--jobs', type=int, default=4)
a = p.parse_args()
os.makedirs(a.out, exist_ok=True)
hold = open(a.out + '/锁', 'a')
try:
    fcntl.flock(hold, fcntl.LOCK_EX | fcntl.LOCK_NB)
except BlockingIOError:
    sys.exit('!! 已经有一份在跑了')
box, lock, old = a.out + '/对局.jsonl', threading.Lock(), {}
if os.path.exists(box):
    for x in open(box):
        if x.endswith('\n'):
            *k, v = json.loads(x)
            old[tuple(k)] = v
cut, she = 3 * foster.A, (general.BRAIN, None)


def half(w, part):
    v = np.load(f'{a.src}/{w}/性子.npy').copy()
    if part == '造':
        v[cut:] = 0
    else:
        v[:cut] = 0
    return v


W = {(w, q): half(w, q) for w in a.ids.split(',') for q in '造走'}
# 按种子轮着打，四种同时长大：中途停下也能看
J = [(w, q, m, foster.TEST + s, t) for s in range(a.seeds) for m in arena.names() for w, q in W for t in (0, 1)]


def play(j):
    w, q, m, s, t = j
    me = (general.BRAIN, W[w, q])
    r = foster.play((m, s, [me, she] if t == 0 else [she, me], 0.3, (0, 0)))
    if not r['error']:
        v = 0.5 if r['result'] == 'draw' else float((r['result'] == 'win') == (t == 0))
        with lock:
            old[j] = v
            with open(box, 'a') as f:
                f.write(json.dumps([*j, v], ensure_ascii=False) + '\n')


t0 = time.time()
general.many([j for j in J if j not in old], a.jobs, play)
with open(a.out + '/结果.txt', 'a') as f:
    for w, q in W:
        full = {tuple(x['key'][1:]): x['score'] for x in pickle.load(open(f'{a.src}/{w}/考0.pkl', 'rb'))}
        k = [j for j in J if j[:2] == (w, q) and j in old]
        v = np.array([old[j] for j in k])
        d = np.array([old[j] - full[j[2:]] for j in k if j[2:] in full])
        x = f'{w} 只留“{q}”：{len(v)} 局，得分 {100 * v.mean():.1f}% ±{196 * v.std() / len(v) ** 0.5:.1f}；比两半都在 {100 * d.mean():+.1f} ±{196 * d.std() / len(d) ** 0.5:.1f}（同题 {len(d)}）'
        f.write(x + '\n')
        print(x, flush=True)
    print(f'{time.time() - t0:.0f} 秒', flush=True)
