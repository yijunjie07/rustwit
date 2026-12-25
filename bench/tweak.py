#!/usr/bin/env python3
"""只改弱点，保留特色：从海选到决赛的两万局里算出性子的哪几处拖后腿，往好的方向改一点，再和没改的比。
算出来的只是猜的，好不好由考试说了算；题和 foster.py 的考试一样。每局都存，断了再运行就接着打。
用法：RW_BUILD=…/build bench/tweak.py 输出文件夹 --src 海选文件夹 --base 养的文件夹 [--like 0.9] [--seeds 23]"""

import argparse, collections, fcntl, json, os, pickle, sys, threading, time

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np

import arena, foster, general

p = argparse.ArgumentParser()
p.add_argument('out')
p.add_argument('--src', required=True)
p.add_argument('--base', required=True)
p.add_argument('--what', default='340全,374走', help='哪种性子，改哪一半：全、造、走')
p.add_argument('--like', type=float, default=0.9, help='改完和原来有多像（夹角余弦）')
p.add_argument('--seeds', type=int, default=23)
p.add_argument('--jobs', type=int, default=4)
a = p.parse_args()
os.makedirs(a.out, exist_ok=True)
hold = open(a.out + '/锁', 'a')
try:
    fcntl.flock(hold, fcntl.LOCK_EX | fcntl.LOCK_NB)
except BlockingIOError:
    sys.exit('!! 已经有一份在跑了')
CUT = 3 * foster.A


def way(W):
    """每个数往哪边改更容易赢。先减去“性子越大越弱”，剩下的才是内容的好坏"""
    S = collections.defaultdict(list)
    for f in ('海选', '海选补', '复赛', '决赛'):
        for l in open(f'{a.src}/{f}.jsonl'):
            r = json.loads(l)
            if not r['error'] and isinstance(r['key'][0], int) and 0 <= r['key'][0] < len(W):
                S[r['key'][0]].append(r['score'])
    i = np.array(sorted(S))
    n, y = np.array([len(S[k]) for k in i], float), np.array([np.mean(S[k]) for k in i])
    size, sd, w = np.linalg.norm(W[i], axis=1), W.std(0) + 1e-9, n**0.5
    B = np.c_[np.ones(len(i)), size, size**2]
    r = y - B @ np.linalg.lstsq(B * w[:, None], y * w, rcond=None)[0]
    K = W[i] / sd * w[:, None]
    return np.linalg.solve(K.T @ K + 3e4 * np.eye(W.shape[1]), K.T @ (r * w)) * sd


W0 = np.load(a.src + '/性子.npz')['W'].astype(float)
c, NEW = way(W0), {}
for q in a.what.split(','):
    w, part = W0[int(q[:-1])], q[-1]
    on = np.ones(len(w), bool)
    if part != '全':
        on[CUT:] = part == '走'
        on[:CUT] = part == '造'
    v, e = w[on], c[on].copy()
    e -= v * (e @ v) / (v @ v)
    x = w.copy()
    x[on] = a.like * v + (1 - a.like**2) ** 0.5 * np.linalg.norm(v) * e / np.linalg.norm(e)  # 大小不变，只转一点方向
    NEW[q] = x
np.savez(a.out + '/性子.npz', **NEW)
box, lock, old, she = a.out + '/对局.jsonl', threading.Lock(), {}, (general.BRAIN, None)
if os.path.exists(box):
    for l in open(box):
        if l.endswith('\n'):
            *k, v = json.loads(l)
            old[tuple(k)] = v
J = [(q, m, foster.TEST + s, t) for s in range(a.seeds) for m in arena.names() for q in NEW for t in (0, 1)]


def play(j):
    q, m, s, t = j
    me = (general.BRAIN, NEW[q])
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
    for q in NEW:
        full = {tuple(x['key'][1:]): x['score'] for x in pickle.load(open(f'{a.base}/{q[:-1]}/考0.pkl', 'rb'))}
        k = [j for j in J if j[0] == q and j in old]
        v = np.array([old[j] for j in k])
        d = np.array([old[j] - full[j[1:]] for j in k if j[1:] in full])
        x = f'{q}，像 {a.like}：{len(v)} 局，得分 {100 * v.mean():.1f}% ±{196 * v.std() / len(v) ** 0.5:.1f}；比没改 {100 * d.mean():+.1f} ±{196 * d.std() / len(d) ** 0.5:.1f}（同题 {len(d)}）'
        f.write(x + '\n')
        print(x, flush=True)
    print(f'{time.time() - t0:.0f} 秒', flush=True)
