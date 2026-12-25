#!/usr/bin/env python3
"""把“看开局定打法”（bench/world.py 学的）打包成一个文件，游戏里直接用：-Drwbrain.ways.N=文件。Eye.java 读它，Opening.java 看地图。
用法：bench/eye.py 看开局目录 输出.eye [--upto 轮数] [--start 三代,小岛解]
      RW_BUILD=…/build bench/eye.py 看开局目录 输出.eye --lib 开局库 --check 12     抽 12 种开局，核对游戏里算的和这里算的一样"""

import argparse, os, re, struct, sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np

import arena, atlas, factory, general, panel, whims, world


def habits(M, d):
    """打法 → 行为：每个数让她多做什么、少做什么（同一张图、同一方的平均是 0，每局的波动是 1）"""
    R = [q for q in factory.rows(d + '/对局.jsonl')]
    Z = np.array([q['z'][t] for q in R for t in (0, 1) if q['z'][t] is not None])
    n = max((len(v) for q in R for v in (q['me'] if q['foe'] is None else [q['me']]) if v), default=39)
    side = lambda v, t, q: v[t] if q['foe'] is None else v
    Y = np.array(
        [
            (side(q['me'], t, q) or [np.nan] * n) + (side(q['go'], t, q) or [np.nan] * 43)
            for q in R
            for t in (0, 1)
            if q['z'][t] is not None
        ],
        float,
    )
    at = np.array([hash((*q['at'], t)) for q in R for t in (0, 1) if q['z'][t] is not None])
    B = np.zeros((M.dim, Y.shape[1]))
    for k in range(Y.shape[1]):
        v, ok = Y[:, k].copy(), ~np.isnan(Y[:, k])
        for w in set(at):
            i = (at == w) & ok
            v[i] -= v[i].mean() if i.any() else 0
        v /= v[ok].std() + 1e-9
        B[:, k] = np.linalg.solve(Z[ok].T @ Z[ok] + 100 * np.eye(M.dim), Z[ok].T @ v[ok])
    names = [f'{t // 60} 分钟时{whims.NAMES[c]}' for t in whims.LOOK for c in range(n // 3)]
    names += [f'{t}{g}' for t in ('开局', '中期', '后期') for g in whims.GO] + ['第一次过半场的时间']
    return names, B


def write(out, M, eye, names, B):
    b, f = b'', lambda *v: struct.pack(f'>{len(v)}f', *map(float, v))
    i, s = lambda *v: struct.pack(f'>{len(v)}i', *map(int, v)), lambda x: struct.pack('>H', len(x.encode())) + x.encode()

    def table(A):
        A = np.atleast_2d(np.asarray(A, float))
        return i(*A.shape) + A.astype('>f4').tobytes()

    b += i(0x45594553, M.dim, len(M.at), *M.at) + f(eye.far, atlas.FACT) + table(eye.start) + table(eye.size)
    b += table(M.Q) + table(M.sd) + table(M.role) + i(len(eye.steps))
    for G, q in eye.steps:
        b += table(G) + table(q)
    b += i(len(M.genes_)) + b''.join(s(g) + f(base, step, r) for (g, base, step), r in zip(M.genes_, M.rest))
    b += i(len(M.yes)) + b''.join(s(g) + bytes([g in M.still]) for g in M.yes)
    b += i(len(names)) + b''.join(map(s, names)) + table(B)
    with open(out + '.tmp', 'wb') as o:
        o.write(b)
    os.replace(out + '.tmp', out)


def check(a, M, eye):
    """在真的游戏里开局，核对她算出来的事实和打法"""
    P = factory.draw(factory.library(a.lib), a.check, 21)
    real, seen = arena.play, {}

    def spy(j):
        g = real(j)
        seen[j[0], j[1]] = open(g['dir'] + '/out.txt', errors='replace').read()
        return g

    arena.play = spy

    def one(n):
        m, i, j, *_ = P[n]
        side = lambda t: (panel.seat(t, general.BRAIN, True, [f'-Drwbrain.ways.{t}={os.path.abspath(a.out)}']), '')
        x = side(0)
        panel.play((m, 990000 + n, 0, (x[0] + [f'-Drwbrain.spots={i},{j}', '-Drwbrain.early=1.01'], ''), side(1), 0))

    general.many(range(len(P)), 4, one)
    bad = 0
    for n, (m, i, j, me, foe) in enumerate(P):
        o = seen.get((m, 990000 + n), '')
        for t, f in ((0, me), (1, foe)):
            r = re.search(rf'^EYE {t} \[(\S+)\] \[(\S+)\] (\S+)', o, re.M)
            if not r:
                bad += 1
                print('没读到', m, i, j, t, o[-300:])
                continue
            F, Z = (np.array([float(v) for v in r[k].split(',')]) for k in (1, 2))
            z = eye(world.phi(f))
            d, e = np.abs(F - world.phi(f)).max(), np.abs(Z - z).max()
            bad += d > 0.05 or e > 0.05
            if d > 0.05 or e > 0.05 or n < 2:
                print(
                    f'{m[:24]} {i},{j} 座 {t}：事实最多差 {d:.3f}（{world.FACTS[int(np.abs(F - world.phi(f)).argmax())]}），打法最多差 {e:.3f}'
                )
    print(f'{len(P)} 种开局、两方都核对：对不上的 {bad}')


def main():
    p = argparse.ArgumentParser()
    p.add_argument('dir')
    p.add_argument('out')
    p.add_argument('--upto', type=int, default=99)
    p.add_argument('--start', default='三代,小岛解')
    p.add_argument('--step', type=float, default=5)
    p.add_argument('--lib')
    p.add_argument('--check', type=int, default=0)
    a = p.parse_args()
    M, q = atlas.Map(a.dir), np.load(a.dir + '/打法册.npz')
    eye = world.load(a.dir, M, {k: q[k] for k in q.files}, a.start, a.step, a.upto)
    names, B = habits(M, a.dir)
    write(a.out, M, eye, names, B)
    print(f'学了 {len(eye.steps)} 轮 → {a.out}（{os.path.getsize(a.out) / 1000:.0f} KB）')
    if a.check:
        check(a, M, eye)


if __name__ == '__main__':
    main()
