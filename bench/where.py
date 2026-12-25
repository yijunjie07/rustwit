#!/usr/bin/env python3
"""看清一局：每半分钟双方的东西在哪。查“她有兵却打不赢”这类问题用。
用法：RW_BUILD=…/build bench/where.py 地图目录 打法册.npz 名字 --map Lake --seat 0 --seed 530000 --foe 原版1.8倍 --out 文件 [--extra 数字=…]"""

import argparse, os, sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np

import arena, atlas, general, panel


def main():
    p = argparse.ArgumentParser()
    p.add_argument('atlas')
    p.add_argument('book')
    p.add_argument('name')
    p.add_argument('--map', required=True)
    p.add_argument('--seat', type=int, default=0)
    p.add_argument('--spots', help='任何一张图的两个出生点，例如 0,3')
    p.add_argument('--seed', type=int, default=530000)
    p.add_argument('--foe', default='原版1.8倍')
    p.add_argument('--extra', default='')
    p.add_argument('--every', type=int, default=30, help='几秒记一次')
    p.add_argument('--out', required=True)
    a = p.parse_args()
    M, wild, t, real = atlas.Map(a.atlas), np.load(panel.TEMPERS), a.seat, arena.play
    m = [x for x in (sorted(os.listdir(arena.MAPS)) if a.spots else arena.names()) if a.map in x and x.endswith('.tmx')][0]
    z = M.zero() if a.name == '她' else np.load(a.book)[a.name]

    def spy(j):
        g = real(j)
        with open(a.out, 'w') as f:
            f.write(open(g['dir'] + '/out.txt', errors='replace').read())
            for x in sorted(os.listdir(g['dir'] + '/log')):
                if '复盘' in x:
                    f.write(f'\n#### {x}\n' + open(f'{g["dir"]}/log/{x}').read())
        return g

    arena.play = spy
    mine = (
        panel.seat(t, general.BRAIN, True, M.options(t, [z]))
        + [f'-Drwbrain.watch={a.every}']
        + ([f'-Drwbrain.spots={a.spots}'] if a.spots else []),
        M.genes(z) + a.extra,
    )
    van = isinstance(panel.FOES[a.foe], int)
    g = panel.play((m, a.seed, t, mine, ([], None) if van else panel.foe(a.foe, 1 - t, wild), panel.FOES[a.foe] if van else 0))
    print(m, '座', t, g['score'], g['minutes'], '分钟')


if __name__ == '__main__':
    main()
