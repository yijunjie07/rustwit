#!/usr/bin/env python3
"""这一局赢在哪里？用真实分叉重打来回答，不靠猜。
先照原样打一局；再从第 2、4、6…分钟分叉：一种继续她的打法，另一种在接下来两分钟里换成平常打法，然后又换回来；
两种各换十几次运气重打到底，比较胜率。掉得最多的那两分钟就是关键，再把那段时间她做了什么列出来。
用法：RW_BUILD=…/build bench/why.py 地图目录 打法册.npz 名字 --map Hills --seed 777 [--seat 0] [--times 12] [--foe 原来的她] [--out 文件]"""

import argparse, os, re, sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np

import arena, atlas, general, panel

LONG = 120  # 换掉她的打法多少秒


def main():
    p = argparse.ArgumentParser()
    p.add_argument('atlas')
    p.add_argument('book')
    p.add_argument('name')
    p.add_argument('--map', default='Hills')
    p.add_argument('--seed', type=int, default=777)
    p.add_argument('--seat', type=int, default=0)
    p.add_argument('--foe', default='原来的她')
    p.add_argument('--times', type=int, default=12)
    p.add_argument('--jobs', type=int, default=4)
    p.add_argument('--out')
    a = p.parse_args()
    M, q, wild = atlas.Map(a.atlas), np.load(a.book), np.load(panel.TEMPERS)
    m = [x for x in arena.names() if a.map in x][0]
    z, t, zero = q[a.name] if a.name in q.files else q[f'{a.name}|{m}|{a.seat}'], a.seat, np.zeros(M.dim)
    # 平常打法：性子归零；手写的数字（耐心、随机度……）一局里不能中途换，所以两种一样，比的只是“偏向哪边”
    tale, real = {}, arena.play

    def spy(j):
        g = real(j)
        d = g['dir'] + '/log'
        tale[j[4].work] = ''.join(open(f'{d}/{f}').read() for f in sorted(os.listdir(d)) if f'team{t}-复盘' in f)
        g['work'] = j[4].work
        return g

    arena.play = spy

    def game(at, normal, luck):
        cuts = [at, at + LONG] if normal else []
        plans = [z, zero, z] if normal else [z]
        mine = panel.seat(t, general.BRAIN, True, M.options(t, plans, cuts)), M.genes(z)
        more = [f'-Drwbrain.reseed={at * 60}:{luck}'] if luck else []
        theirs, genes = panel.foe(a.foe, 1 - t, wild)
        return panel.play((m, a.seed, t, mine, (theirs + more, genes), 0))

    first = game(0, False, 0)
    story = list(tale.values())[-1]
    lines = [
        f'{m[4:].split(".")[0]}，{t} 号位，种子 {a.seed}，对 {a.foe}：{ {1.0: "赢", 0.0: "输", 0.5: "平"}[first["score"]] }，{first["minutes"]} 分钟'
    ]
    T = [s for s in range(60, int(first['minutes'] * 60) - 60, LONG)][:7]
    J = [(at, n, 1000 + k) for at in T for n in (False, True) for k in range(a.times)]
    R = general.many(J, a.jobs, lambda j: game(*j)['score'])
    best = (-9, None)
    for at in T:
        x, y = (np.array([r for j, r in zip(J, R) if j[0] == at and j[1] == n]) for n in (False, True))
        d, e = x.mean() - y.mean(), 1.96 * (x.var() / len(x) + y.var() / len(y)) ** 0.5
        lines.append(
            f'  第 {at // 60}–{(at + LONG) // 60} 分钟：照她的打 {100 * x.mean():.0f}%，换成平常打 {100 * y.mean():.0f}%，差 {100 * d:+.0f} ±{100 * e:.0f}'
        )
        if d > best[0]:
            best = d, at, e
    if best[1] is not None:
        d, at, e = best
        lines.append(
            f'最关键的是第 {at // 60}–{(at + LONG) // 60} 分钟'
            + ('（差别超过误差）' if d > e else '（差别还在误差里，只能说可能）')
            + '，这段时间她：'
        )
        for l in story.split('\n'):
            k = re.match(r'(\d+):(\d+)  (.*)', l)
            if k and at - 5 <= int(k[1]) * 60 + int(k[2]) <= at + LONG + 5:
                lines.append('    ' + l)
    print('\n'.join(lines), flush=True)
    if a.out:
        with open(a.out, 'a') as f:
            f.write('\n'.join(lines) + '\n\n')


if __name__ == '__main__':
    main()
