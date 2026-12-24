#!/usr/bin/env python3
"""给部队换命令，能不能改变输赢？不训练。
从同一局的同一刻分叉：一条照原来的手写指挥，四条各用一组随机命令（部队随机分 1-3 群，各去一个随机地方，保持 2 分钟）。
每条换 8 次之后的运气，打到底。用法：bench/orders.py 输出目录 [--spots 16 --reps 8]   断了用同一条命令接着跑"""

import argparse
import hashlib
import json
import os
import re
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
ARMS = [0, 1, 2, 3, 4]  # 0 = 原来的手写指挥
HOLD, LATER = 120, 180


def spots(n):
    """第几号局面：地图、种子、哪一边换命令、第几秒分叉"""
    names = arena.names()
    return [(names[i % len(names)], 7000 + i, i % 2, (240, 300, 360, 420)[i % 4]) for i in range(n)]


def play(job):
    i, arm, rep, (name, seed, side, at) = job
    a = argparse.Namespace(work=tempfile.mkdtemp(prefix='rw-ord-', dir='/tmp'), min=25, plan='', versus='')
    x = [
        f'-Drwbrain.guess={B}猜对手.guess',
        '-Drwbrain.rows=true',
        '-Drwbrain.early=4',
        f'-Drwbrain.reseed={at * 60 + 20}:{900 + rep}',
    ]
    for t in (0, 1):
        x += [
            f'-Drwbrain.mind.{t}=fixed',
            f'-Drwbrain.buy.{t}={B}买兵-第七期.buy',
            f'-Drwbrain.micro.{t}={B}微操.net',
            f'-Drwbrain.heat.{t}=0.3',
        ]
    if arm:
        x.append(f'-Drwbrain.trial.{side}={i * 100 + arm}:{at}:{HOLD}')
    a.extra = lambda _: x
    g = arena.play((name, seed, side, 0, a))
    out = open(g['dir'] + '/out.txt', errors='replace').read()
    R = [records.rows(f"{g['dir']}/log/team{t}.rows.csv") for t in (0, 1)]
    before = hashlib.md5(b''.join(r[r[:, 0] <= at].tobytes() for r in R)).hexdigest()[:10]
    force = []
    for r in (R[side], R[1 - side]):  # 分叉 3 分钟后双方的兵力（陆海空）
        v = (500 * (np.exp(r[:, records.H + 9 : records.H + 12]) - 1)).sum(1)
        force.append(float(np.interp(at + LATER, r[:, 0], v)))
    shutil.rmtree(a.work, ignore_errors=True)
    order = (re.findall(r'^TRIAL(.*)', out, re.M) or [''])[0].strip()
    return dict(
        spot=i,
        arm=arm,
        rep=rep,
        result=g.get('result'),
        error=g['error'],
        minutes=g.get('minutes', 0),
        before=before,
        order=order,
        force=force,
    )


def table(R, n, reps, f):
    z = np.full((n, len(ARMS), reps), np.nan)
    for r in R:
        z[r['spot'], r['arm'], r['rep']] = f(r)
    return z


def report(R, n, reps, say):
    P = spots(n)
    say(f"{len(R)} 局，出错 {sum(r['error'] for r in R)}")
    same = sum(len({r['before'] for r in R if r['spot'] == i}) == 1 for i in range(n))
    orders = sum(len({r['order'] for r in R if r['spot'] == i and r['arm'] == a}) == 1 for i in range(n) for a in ARMS[1:])
    say(f'分叉前完全相同的局面 {same}/{n}；同一组命令每次都一样 {orders}/{n * 4}')
    twins = sum(len({r['order'] for r in R if r['spot'] == i and r['arm']}) < 4 for i in range(n))
    say(f'四种随机命令里有重复的局面 {twins}/{n}')
    win = table(R, n, reps, lambda r: {'win': 1.0, 'loss': 0.0}.get(r['result'], 0.5))
    lead = table(R, n, reps, lambda r: np.log((r['force'][0] + 500) / (r['force'][1] + 500)))
    say('\n每个局面的胜率（手写 | 四种随机命令）')
    for i, (name, _, _, at) in enumerate(P):
        say(
            f'  {i:2} {name[4:20]:16} 第{at // 60}分  {100 * win[i, 0].mean():3.0f} | '
            + ' '.join(f'{100 * q.mean():3.0f}' for q in win[i, 1:])
        )
    rng = np.random.default_rng(1)
    for what, z, unit, k in (('胜率', win, '个百分点', 100), ('3 分钟后的兵力比（对数）', lead, '', 1)):
        for label, arms in (('四种随机命令之间', slice(1, 5)), ('五种都算', slice(0, 5))):
            q = z[:, arms]
            stat = lambda u: float(((u.mean(2) - u.mean((1, 2))[:, None]) ** 2).sum())
            real, flat = stat(q), q.reshape(n, -1)
            luck = [stat(rng.permuted(flat, axis=1).reshape(q.shape)) for _ in range(4000)]
            true = max(0, q.mean(2).var(1, ddof=1).mean() - q.var(2, ddof=1).mean() / reps) ** 0.5
            say(
                f'{what}，{label}：命令造成的差别约 {k * true:.2f}{unit}；纯靠运气也能这么大的可能 {np.mean([l >= real for l in luck]):.4f}'
            )
        gain, mean = [], []
        for _ in range(400):  # 一半局挑最好的命令，另一半算分，免得把运气当本事
            o = rng.permutation(reps)
            x, y = o[: reps // 2], o[reps // 2 :]
            best = z[:, 1:][:, :, x].mean(2).argmax(1)
            got = z[np.arange(n), best + 1][:, y].mean(1)
            gain.append(got - z[:, 0][:, y].mean(1))
            mean.append(got - z[:, 1:][:, :, y].mean((1, 2)))
        for label, v in (('比手写指挥', gain), ('比随便挑一种随机命令', mean)):
            v = np.mean(v, 0)
            boot = np.percentile([v[rng.integers(0, n, n)].mean() for _ in range(4000)], [2.5, 97.5])
            say(f'  {what}：四种里挑最好的，{label} {k * v.mean():+.2f}{unit}（{k * boot[0]:+.2f} 到 {k * boot[1]:+.2f}）')
        say(f'  {what}：手写平均 {k * z[:, 0].mean():.2f}，随机命令平均 {k * z[:, 1:].mean():.2f}')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('out')
    ap.add_argument('--spots', type=int, default=16)
    ap.add_argument('--reps', type=int, default=8)
    ap.add_argument('--jobs', type=int, default=6)
    a = ap.parse_args()
    os.nice(5)
    os.makedirs(a.out, exist_ok=True)
    f = a.out + '/对局.jsonl'
    R = [json.loads(l) for l in open(f)] if os.path.exists(f) else []
    done = {(r['spot'], r['arm'], r['rep']) for r in R}
    J = [
        (i, arm, rep, p)
        for rep in range(a.reps)
        for i, p in enumerate(spots(a.spots))
        for arm in ARMS
        if (i, arm, rep) not in done
    ]
    t = time.time()
    with ThreadPoolExecutor(a.jobs) as ex, open(f, 'a') as o:
        for k, x in enumerate(as_completed([ex.submit(play, j) for j in J]), 1):
            R.append(x.result())
            o.write(json.dumps(R[-1], ensure_ascii=False) + '\n')
            o.flush()
            if k % 80 == 0:
                print(f'{k}/{len(J)} 局，{time.time() - t:.0f} 秒', flush=True)
    with open(a.out + '/结果.txt', 'w') as o:
        report(R, a.spots, a.reps, lambda s: (print(s, flush=True), print(s, file=o)))


if __name__ == '__main__':
    main()
