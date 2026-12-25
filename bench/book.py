#!/usr/bin/env python3
"""从画好的战略地图里挑打法，写成“打法册”，交给考官团（panel.py）考。
用法：bench/book.py 地图目录 打法册.npz [--far 10,14] [--kinds 6] [--gap 9]
    强10、强14：离原来的她不超过 10、14 的地方里最强的一点
    看图14：每张图、每个出生点各用专门的一点
    花样1…：和前面的都离得够远、但地图认为差不多强的打法；拿不准的地方每次按不同的“说得通的地图”来猜
最后用大白话说说每种打法和平常比多做什么、少做什么"""

import argparse, os, sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np

import atlas_fit


def main():
    p = argparse.ArgumentParser()
    p.add_argument('out')
    p.add_argument('book')
    p.add_argument('--far', default='10,14')
    p.add_argument('--kinds', type=int, default=6)
    p.add_argument('--gap', type=float, default=9)
    p.add_argument('--old', help='以前的地图，逗号隔开：只用来看每种打法会带来什么行为')
    a = p.parse_args()
    C, far = atlas_fit.Chart(a.out), [float(q) for q in a.far.split(',')]
    M, B, P = C.M, {}, lambda v: 100 / (1 + np.exp(-v))
    for f in far:
        B[f'强{f:.0f}'] = C.best(f)[1]
    if '看图' in C.W or '看座位' in C.W:
        for k, m in enumerate(C.maps):
            for t in (0, 1):
                B[f'看图{far[-1]:.0f}|{m}|{t}'] = C.best(far[-1], k, t, tries=2)[1]
    got = [B[f'强{far[-1]:.0f}']]
    for i in range(a.kinds):
        some = atlas_fit.Chart(a.out, np.random.default_rng(100 + i))
        got.append(some.best(far[-1], tries=2, seed=i, avoid=got, gap=a.gap)[1])
        B[f'花样{i + 1}'] = got[-1]
    np.savez(a.book, **{k: np.round(v, 2) for k, v in B.items()})
    H = atlas_fit.habits(a.old.split(',') + [a.out] if a.old else [a.out])
    for k, z in B.items():
        if '|' not in k:
            print(f'{k}：预测 {P(C.worth(z)[0]):.0f}%；{atlas_fit.tell(z @ H, 7)}\n      {M.genes(z)}')
    spot = [
        C.worth(B[f'看图{far[-1]:.0f}|{m}|{t}'], k, t)[0]
        for k, m in enumerate(C.maps)
        for t in (0, 1)
        if f'看图{far[-1]:.0f}|{m}|{t}' in B
    ]
    if spot:
        same = [C.worth(got[0], k, t)[0] for k in range(len(C.maps)) for t in (0, 1)]
        print(f'看图{far[-1]:.0f}：预测 {np.mean(P(np.array(spot))):.0f}%（全用同一个：{np.mean(P(np.array(same))):.0f}%）')


if __name__ == '__main__':
    main()
