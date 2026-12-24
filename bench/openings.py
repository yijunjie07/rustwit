#!/usr/bin/env python3
"""前 4 分钟决定多少输赢？不训练。
每张图让她和自己打出几种不同的开局（只换种子），到第 4 分钟换几次之后的运气，各打到底。
开局之间差得多、同一开局换运气差得少，就说明输赢在开局。用法：bench/openings.py 输出目录 [--openings 8 --reps 4]   断了用同一条命令接着跑"""

import argparse
import collections
import hashlib
import json
import os
import shutil
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import arena
import numpy as np
import records

B = arena.P + '/大脑/'
AT = 240  # 第几秒换运气
LOOK = ['存款', '一级矿', '二级矿', '三级矿', '工程兵', '陆军厂', '空军厂', '船厂', '能造重坦', '陆军', '空军', '海军', '炮塔']


def play(job):
    name, opening, rep = job
    a = argparse.Namespace(work=tempfile.mkdtemp(prefix='rw-open-', dir='/tmp'), min=25, plan='', versus='')
    x = [
        f'-Drwbrain.guess={B}猜对手.guess',
        '-Drwbrain.rows=true',
        '-Drwbrain.early=4',
        f'-Drwbrain.reseed={AT * 60 + 20}:{500 + rep}',
    ]
    for t in (0, 1):
        x += [
            f'-Drwbrain.mind.{t}=fixed',
            f'-Drwbrain.buy.{t}={B}买兵-第七期.buy',
            f'-Drwbrain.micro.{t}={B}微操.net',
            f'-Drwbrain.heat.{t}=0.3',
        ]
    a.extra = lambda _: x
    g = arena.play((name, 8100 + opening, 0, 0, a))
    d = g['dir'] + '/log/'
    R = [records.rows(f'{d}team{t}.rows.csv') for t in (0, 1)]
    before = hashlib.md5(b''.join(r[r[:, 0] <= AT].tobytes() for r in R)).hexdigest()[:10]
    after = hashlib.md5(b''.join(r[r[:, 0] > AT].tobytes() for r in R)).hexdigest()[:10]
    state = {}
    for at in (120, AT):
        both = []
        for r in R:
            q = r[r[:, 0] <= at][-1]
            v = [float(z) for z in q[records.H : records.H + records.OWN]]
            for k in (0, 9, 10, 11, 12):
                v[k] = 500 * (float(np.exp(v[k])) - 1)
            both.append(dict(zip(LOOK, v), 收入=float(q[-2]), 建筑总值=float(q[-1])))
        state[str(at)] = both
    buys = []
    for t in (0, 1):
        L = [l.rstrip('\n').split(',') for l in open(f'{d}team{t}.done.csv')]
        buys.append([[k, int(s)] for _, k, s in L if int(s) <= AT])
    shutil.rmtree(a.work, ignore_errors=True)
    return dict(
        map=name,
        opening=opening,
        rep=rep,
        result=g.get('result'),
        error=g['error'],
        minutes=g.get('minutes', 0),
        before=before,
        after=after,
        state=state,
        buys=buys,
    )


def report(R, names, no, reps, say):
    W = np.full((len(names), no, reps), np.nan)
    D = {}
    for r in R:
        k = (names.index(r['map']), r['opening'])
        W[(*k, r['rep'])] = {'win': 1.0, 'loss': 0.0}.get(r['result'], 0.5)  # 0 号位赢不赢
        D[k] = r
    say(f"{len(R)} 局，出错 {sum(r['error'] for r in R)}")
    kinds = lambda f, k: len({r[f] for r in R if (names.index(r['map']), r['opening']) == k})
    say(
        f"同一开局分叉前完全相同 {sum(kinds('before', k) == 1 for k in D)}/{len(D)}；换运气后都不同 {sum(kinds('after', k) == reps for k in D)}/{len(D)}"
    )
    say('\n0 号位赢的局数（每格一种开局，满分 %d）' % reps)
    for i, m in enumerate(names):
        say(f'  {m[4:20]:16} ' + ' '.join(f'{v:3.1f}' for v in W[i].sum(1)) + f'   合计 {100 * W[i].mean():.0f}%')
    M = W.mean(2)
    sure = ((M == 0) | (M == 1)).sum()
    rng = np.random.default_rng(1)
    flat = W.reshape(len(names), -1)
    stat = lambda u: float(((u.mean(2) - u.mean((1, 2))[:, None]) ** 2).sum())
    luck = [rng.permuted(flat, axis=1).reshape(W.shape) for _ in range(4000)]
    p = np.mean([stat(u) >= stat(W) for u in luck])
    chance = np.mean([((u.mean(2) == 0) | (u.mean(2) == 1)).sum() for u in luck])
    say(f'\n{reps} 次运气结果全一样的开局 {sure}/{M.size}；如果开局没用，只会有约 {chance:.0f} 个')
    later = W.var(2, ddof=1).mean()
    opening = max(0, M.var(1, ddof=1).mean() - later / reps)
    place = max(0, M.mean(1).var(ddof=1) - M.var(1, ddof=1).mean() / no)
    total = later + opening + place
    say(
        f'输赢由什么决定：地图和出生点 {100 * place / total:.0f}%，开局 {100 * opening / total:.0f}%，4 分钟以后 {100 * later / total:.0f}%；开局没用却这么巧的可能 {p:.4f}'
    )
    # 好开局差在哪：同一张图里，两边的差别和输赢的关系
    Y = (M - M.mean(1, keepdims=True)).ravel()
    keys = list(np.ndindex(M.shape))

    def relate(label, f):
        X = np.array([f(D[k]) for k in keys], float).reshape(M.shape)
        X = (X - X.mean(1, keepdims=True)).reshape(M.shape)
        if X.std() < 1e-6:
            return None
        c = lambda z: float(np.corrcoef(z.ravel(), Y)[0, 1])
        real = c(X)
        q = np.mean([abs(c(rng.permuted(X, axis=1))) >= abs(real) for _ in range(2000)])
        return abs(real), f'  {label:14} 相关 {real:+.2f}  碰巧的可能 {q:.4f}'

    for at in ('120', str(AT)):
        L = [relate(f, lambda r, f=f: r['state'][at][0][f] - r['state'][at][1][f]) for f in [*LOOK, '收入', '建筑总值']]
        say(f'\n第 {int(at) // 60} 分钟时，比对手多什么会赢（共查 {len(L)} 项）')
        for _, s in sorted(filter(None, L), reverse=True)[:7]:
            say(s)
    total = collections.Counter(k for r in D.values() for t in (0, 1) for k, _ in r['buys'][t])
    top = [k for k, _ in total.most_common(14)]
    L = [relate(k, lambda r, k=k: sum(x == k for x, _ in r['buys'][0]) - sum(x == k for x, _ in r['buys'][1])) for k in top]
    say(f'\n前 4 分钟多买了什么会赢（共查 {len(L)} 项）')
    for _, s in sorted(filter(None, L), reverse=True)[:7]:
        say(s)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('out')
    ap.add_argument('--openings', type=int, default=8)
    ap.add_argument('--reps', type=int, default=4)
    ap.add_argument('--maps', type=int, default=9)
    ap.add_argument('--jobs', type=int, default=4)
    a = ap.parse_args()
    os.nice(5)
    os.makedirs(a.out, exist_ok=True)
    names, f = arena.names()[: a.maps], a.out + '/对局.jsonl'
    R = [json.loads(l) for l in open(f)] if os.path.exists(f) else []
    done = {(r['map'], r['opening'], r['rep']) for r in R}
    J = [(m, o, rep) for rep in range(a.reps) for o in range(a.openings) for m in names if (m, o, rep) not in done]
    t = time.time()
    with ThreadPoolExecutor(a.jobs) as ex, open(f, 'a') as out:
        for k, x in enumerate(as_completed([ex.submit(play, j) for j in J]), 1):
            R.append(x.result())
            out.write(json.dumps(R[-1], ensure_ascii=False) + '\n')
            out.flush()
            if k % 72 == 0:
                print(f'{k}/{len(J)} 局，{time.time() - t:.0f} 秒', flush=True)
    with open(a.out + '/结果.txt', 'w') as out:
        report(R, names, a.openings, a.reps, lambda s: (print(s, flush=True), print(s, file=out)))


if __name__ == '__main__':
    main()
