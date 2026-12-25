#!/usr/bin/env python3
"""把一批打法和“什么局面选哪种”写成一个文件，给 Plan.java 用（-Drwbrain.ways.N=文件）。
用法：bench/ways.py 输出.ways --atlas 地图目录 --book 打法册.npz [--only 名字,名字] [--when 换打法目录] [--heat 0.02] [--margin 0.03] [--every 60]
heat：几种打法差不多好时有多随便挑（胜率差多少才算差很多）；margin：预计能多赢这么多才换打法；没有 --when 就开局挑一次，不再换"""

import argparse, os, struct, sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np

import atlas, atlas_fit, when

A, C, MORE, MOREB, P, S = 41, 38, 15, 3, 11, 30  # 和 Buyer.A、General.C、General.MORE、Buyer.MORE、Buyer.P、Plan.S 一样


def words(d, n=3):
    """这种打法和平常比，最明显的几处"""
    return atlas_fit.tell(d, n).replace('+', '多').replace('-', '少')


def write(out, M, Z, text, start, here, worth, how, mu, sd, heat, margin, every, first=90):
    s = lambda x: struct.pack('>H', len(x.encode())) + x.encode()
    f = lambda v: np.asarray(v, '>f4').tobytes()
    b = struct.pack('>iiffii', 0x57415953, len(Z), heat, margin, every, first)
    for k in range(S):
        b += s(when.LOOK[k]) + f([mu[k], sd[k]])
    for k, z in enumerate(Z):
        b += s(text[k]) + s(M.genes(z))
        w = M.whim(z)
        buy = np.zeros((3, A + MOREB))
        buy[:, :A] = w[:123].reshape(3, A)
        if M.fund:
            buy[:, A : A + 1 + M.spare] = atlas.FACT * M.part(z, M.where + 2)[1:]
        go, second = np.zeros((3, C + MORE)), np.zeros((3, C + MORE))
        go[:, :C] = second[:, :C] = w[123:].reshape(3, C)
        if M.role is not None:
            second[:, :C] += (M.role @ M.part(z, 1) * M.sd[123:]).reshape(3, C)
            n = len(M.part(z, 2))
            go[:, C : C + n], second[:, C : C + n] = atlas.FACT * M.part(z, 2), atlas.FACT * M.part(z, 3)
        site = np.repeat(M.site(z)[None], 3, 0) if M.sites else np.zeros((3, P))
        b += f(buy.ravel()) + f(go.ravel()) + f(second.ravel()) + f(site.ravel()) + f([start[k]])
        b += struct.pack('>i', len(here)) + b''.join(s(m) + f([v[k]]) for m, v in here.items())
        b += f([worth[k]]) + f(how[k])
    with open(out + '.tmp', 'wb') as o:
        o.write(b)
    os.replace(out + '.tmp', out)


def main():
    p = argparse.ArgumentParser()
    p.add_argument('out')
    p.add_argument('--atlas', required=True)
    p.add_argument('--book', required=True)
    p.add_argument('--only')
    p.add_argument('--old', help='以前的地图，逗号隔开：只用来写解说')
    p.add_argument('--when')
    p.add_argument('--heat', type=float, default=0.02)
    p.add_argument('--margin', type=float, default=0.03)
    p.add_argument('--every', type=int, default=60)
    a = p.parse_args()
    M, q = atlas.Map(a.atlas), np.load(a.book)
    names = a.only.split(',') if a.only else [k for k in q.files if '|' not in k]
    Z = np.array([q[k] for k in names])
    P = lambda v: 1 / (1 + np.exp(-v)) - 0.5
    C_ = atlas_fit.Chart(a.atlas) if os.path.exists(a.atlas + '/地图.npz') else None
    start = P(C_.worth(Z)) if C_ else np.zeros(len(Z))
    here = {f'{m}|{t}': P(C_.worth(Z, k, t)) for k, m in enumerate(C_.maps) for t in (0, 1)} if C_ else {}
    worth, how, mu, sd, margin = start, np.zeros((len(Z), S)), np.zeros(S), np.ones(S), a.margin
    if a.when:
        w = np.load(a.when + '/局势.npz')
        E, e2 = atlas_fit.effect(M, Z), w['e2']
        n, v = E.shape[1], w['mid']
        worth = np.hstack([E, E**2 - e2]) @ v[: 2 * n]
        how, mu, sd = E @ v[2 * n :].reshape(n, S), w['mid_mu'], w['mid_sd']
    else:
        margin = 9e9  # 不知道什么时候该换，就不换
    H = atlas_fit.habits(a.old.split(',') + [a.atlas] if a.old else [a.atlas])
    write(a.out, M, Z, [words(z @ H) for z in Z], start, here, worth, how, mu, sd, a.heat, margin, a.every)
    for k, z in zip(names, Z):
        print(f'{k}：{words(z @ H)}')
    print(f'{len(Z)} 种打法 → {a.out}（{os.path.getsize(a.out) / 1000:.0f} KB）')


if __name__ == '__main__':
    main()
