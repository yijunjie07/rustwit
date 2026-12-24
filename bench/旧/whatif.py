#!/usr/bin/env python3
"""同一局重来，换个做法：前 T 秒完全一样，之后 4 分钟分别换一种做法，再打 3 分钟看谁的局面好。
用法：.venv/bin/python bench/whatif.py 大脑.buy 输出.pkl [buy|soft|war] [每种对手几组] [同时几局]"""

import sys, os, pickle, time, numpy as np

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from concurrent.futures import ThreadPoolExecutor

KIND = ['aa', 'heavy', 'wall', 'air', 'guns', 'eco']
WHIM = {
    'buy': [k + ':{}:{}' for k in KIND],
    'soft': [k + ':{}:{}:1' for k in KIND],
    'war': ['war-' + k + ':{}:{}' for k in ('charge', 'hold', 'small', 'big', 'bold', 'timid')],
}
HOLD, AFTER = 240, 180


def group(ex, f, whims, m, seed, side, foe, T):
    """一组：同一局的几种走法，第一种是照常，返回每种走法的 future"""
    import school

    def one(w):
        me = f + (w and '@' + w.format(T, T + HOLD))
        return school.game((m, seed, side, [me, foe] if side == 0 else [foe, me], 0, 1), 0, (T + HOLD + AFTER) // 60)

    return [ex.submit(one, w) for w in [''] + whims]


def worth(r):
    """这种走法打完以后我方的局面，0 到 1"""
    import school

    q = school.games_of([r])
    return q[0][3][r[0]['side']] if q else np.nan


def same(rs, T):
    """分岔之前每次选择是不是真的一样"""
    a = [[(c[0], c[1]) for c in r[2][r[0]['side']] if c[0] < T] for r in rs]
    return all(x == a[0] for x in a)


if __name__ == '__main__':
    me, out, mode = os.path.abspath(sys.argv[1]), sys.argv[2], sys.argv[3]
    n, jobs = int(sys.argv[4]), int(sys.argv[5])
    sys.argv = ['school.py', '--out', '/tmp']
    import school, arena

    maps = [
        m
        for m in sorted(os.listdir(arena.MAPS))
        if m.startswith('[p2]') and m.endswith('.tmx') and any(q in m for q in school.A.maps.split(','))
    ]
    W = WHIM[mode]
    t = time.time()
    r = {}
    FOE = (
        {'自己': me, '手写版': 'rules:', '小兵海': me + '@swarm', '空军': me + '@air'}
        if mode == 'war'
        else {'空军': me + '@air', '炮塔': me + '@wall', '小兵海': me + '@swarm', '重炮': me + '@guns'}
    )
    with ThreadPoolExecutor(jobs) as ex:
        J = {
            (o, k): (
                group(ex, me, W, maps[k % len(maps)], 60000 + k, k // len(maps) % 2, FOE[o], 240 + 180 * (k // 2 % 2)),
                240 + 180 * (k // 2 % 2),
            )
            for k in range(n)
            for o in FOE
        }
        for q, (fs, T) in J.items():
            r[q] = [f.result() for f in fs]
    V = {o: np.array([[worth(x) for x in r[o, k]] for k in range(n)]) for o in FOE}
    pickle.dump(V, open(out, 'wb'))
    print(
        f"{len(J) * (len(W) + 1)} 局，{time.time() - t:.0f} 秒；出错 {sum(x[0]['error'] for g in r.values() for x in g)}；分岔前完全一样 {sum(same(r[q], T) for q, (_, T) in J.items())}/{len(r)} 组"
    )
    print('和照常相比，局面好了多少（百分点，括号里是误差）')
    name = [w.split(':')[0].replace('war-', '') for w in W]
    print(' ' * 10 + ''.join(f'{w:>13}' for w in name))
    D = {o: 100 * (V[o][:, 1:] - V[o][:, :1]) for o in FOE}
    D['合起来'] = np.vstack(list(D.values()))
    for o, d in D.items():
        print(f"{o:6}\t" + ''.join(f'{a:+8.1f}({s:3.1f})' for a, s in zip(np.nanmean(d, 0), np.nanstd(d, 0) / len(d) ** 0.5)))
