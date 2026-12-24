"""读对局记录：每方的局势、每次选择、每个单位的战绩。只读，不训练。"""

import numpy as np

K, OWN, NX = 35, 13, 28
H = 2 + K
NR = H + NX + 2
GUESS, MATCH = 8, 3
S, F = NX + 8 + GUESS, 38 + MATCH


def rows(f):
    try:
        L = [r for r in (l.split(',') for l in open(f)) if len(r) == NR]
        return np.array(L, dtype=np.float32).reshape(-1, NR)
    except OSError:
        return np.zeros((0, NR), np.float32)


def choices(f):
    """[(秒, 选了第几个, 当时概率, 局势, 各选择)]，数值是百分之一"""
    try:
        z = np.fromfile(f, '>i2').astype(np.int16)
    except OSError:
        return []
    r, i = [], 0
    while i + 4 <= len(z):
        n = int(z[i + 1])
        e = i + 4 + S + n * F
        if e > len(z):
            break
        r.append((int(z[i]), int(z[i + 2]), z[i + 3] / 30000, z[i + 4 : i + 4 + S], z[i + 4 + S : e].reshape(n, F)))
        i = e
    return r


def deeds(d, C):
    """每一方每次真正买成的战斗单位和炮塔：[(第几次选择, 类型, 造价, 出生秒, 死亡秒或-1, 打掉的价值)]"""
    try:
        U = [
            (int(a), t, int(c), int(b), int(x), int(v))
            for a, t, c, b, x, v in (l.strip().split(',') for l in open(d + '/deeds.csv'))
        ]
    except OSError:
        return [[], []]
    r = []
    for t in (0, 1):
        q, o = {}, []
        for u in U:
            if u[0] == t and u[3] > 1:
                q.setdefault(u[1], []).append(u)
        try:
            B = [l.rstrip('\n').split(',') for l in open(f'{d}/team{t}.done.csv')]
        except OSError:
            B = []
        for row, key, sec in B:  # 同一种东西：先买的先造好
            L = q.get(key.replace('·前线', ''))
            while L and L[0][3] < int(sec) - 3:
                L.pop(0)
            if L:
                u = L.pop(0)
                o.append((int(row), *u[1:]))
        r.append(o)
    return r


def fights(f):
    return f[23] > 0 or f[24] > 0 or f[14] > 0 or f[15] > 0
