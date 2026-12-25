#!/usr/bin/env python3
"""花样：在差不多一样强的前提下，找看起来最不一样的一批打法。
从地图认为最强的一点出发，问：允许最多少赢几分（--cost），往哪边走，行为变化最大？往那边走到底，就是一种新花样；
再要求每种花样和已有的都离得够远。不起名字，不由人写。这些只是候选，强不强要交给 panel.py 真打。
用法：bench/variety.py 地图目录 花样册.npz --old 旧地图,旧地图 [--kinds 12] [--cost 3] [--far 10]"""

import argparse, os, sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np

import atlas_fit, whims


def visible(n):
    """只算对手看得见的行为：造了什么、去打哪里、多早、从哪边。钱和小队怎么编组是她自己的事"""
    c = (n - 43) // 3
    me, go = np.ones(c), np.ones(len(whims.GO))
    me[0] = 0
    for k, name in enumerate(whims.GO):
        go[k] = name not in ('几队', '每队多大', '进攻')
    return np.r_[np.tile(me, 3), np.tile(go, 3), 1]


def spread(C, H, top, cost, kinds, r, far):
    """一批花样。H：打法 → 行为。每一步：随机挑一个还没被占的行为方向，在“最多少赢 cost”的范围里走到最远"""
    M, got, look = C.M, [top], lambda z: z @ H
    p = C.worth  # 按对数几率算：靠近 100% 时，几分的差别没有意义
    size = np.r_[np.full(M.n, 3.3), np.ones(M.dim - M.n)]
    if M.role is not None:
        size[M.at[1] : M.at[4]], size[M.at[4] : M.at[5]] = 3, 0.2
    floor = p(top)[0] - cost / 25  # 50% 附近，1 分 = 0.04
    for _ in range(kinds):
        best = (-1, None)
        for _ in range(14):
            # 从已有花样之外的方向里抽一个行为目标，沿着它走，边走边退回到够强的范围里
            v = r.normal(size=H.shape[1])
            for g in got[1:]:
                u = look(g - top)
                v -= u * (u @ v) / (u @ u + 1e-9)
            push = (H @ v) * size**2
            push /= np.linalg.norm(push / size) + 1e-9
            z = top.copy()
            for _ in range(60):
                w = M.fix(z + 0.35 * push)
                k = np.linalg.norm((w - top)[: M.n])
                w[: M.n] = top[: M.n] + (w - top)[: M.n] * min(1, far / (k + 1e-9))
                E = np.eye(M.dim) * 1e-2
                for _ in range(6):  # 太弱了就顺着“更强”的方向修一修
                    if p(w)[0] >= floor:
                        break
                    g = (C.worth(w + E) - C.worth(w - E)) / 2e-2 * size
                    w = M.fix(w + g / (np.linalg.norm(g) + 1e-9) * size * 0.4)
                if p(w)[0] < floor:
                    break
                z = w
            near = min(np.linalg.norm(look(z - g)) for g in got)
            if near > best[0]:
                best = near, z.copy()
        got.append(best[1])
    return got


def main():
    q = argparse.ArgumentParser()
    q.add_argument('out')
    q.add_argument('book')
    q.add_argument('--old', default='')
    q.add_argument('--kinds', type=int, default=12)
    q.add_argument('--cost', type=float, default=3, help='最多允许少赢几分（按地图的预测）')
    q.add_argument('--far', type=float, default=10, help='主轴上离最强点最远多少：再远预测就不可信')
    q.add_argument('--top', type=float, default=10, help='最强点离原来的她最远多少')
    a = q.parse_args()
    C, r = atlas_fit.Chart(a.out), np.random.default_rng(5)
    H = atlas_fit.habits([*filter(None, a.old.split(',')), a.out])
    seen = H * visible(H.shape[1])
    top = C.best(a.top)[1]
    Z = spread(C, seen, top, a.cost, a.kinds, r, a.far)
    np.savez(a.book, **{('最强' if k == 0 else f'花{k}'): np.round(z, 2) for k, z in enumerate(Z)})
    P = lambda z: 100 / (1 + np.exp(-C.worth(z)[0]))
    for k, z in enumerate(Z):
        d = min((np.linalg.norm((z - g) @ seen) for g in Z if g is not z), default=0)
        print(
            f'{"最强" if k == 0 else f"花{k}"}：预测 {P(z):.0f}%，离最近的一种 {d:.1f}；{atlas_fit.tell((z - (top if k else 0)) @ seen, 6)}'
        )


if __name__ == '__main__':
    main()
