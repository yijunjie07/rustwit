#!/usr/bin/env python3
"""难题：照平常打几乎必输的局面，看她能不能自己找出赢的打法。
例如小岛 1 号位：她打自己，0 号位赢 100%，因为中间两口矿离 0 号位近一点。
做法：先大胆乱试，看哪些打法赢过，再往赢的方向挪，围着新的地方接着试；一轮一轮来。最后用新题和“照平常打”比。
不写任何打法，也不告诉她为什么输。
用法：RW_BUILD=…/build bench/puzzle.py 目录 --atlas 地图目录 --map Small --seat 1 --foe 原来的她 [--rounds 5 --games 720] [--cloud inf]
      --map 全部 --seat 2 = 九张图、两个出生点都打。断了用同一条命令接着来"""

import argparse, json, os, sys, threading, time

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np

import arena, atlas, atlas_fit, cloud, general, panel, world


def worth(g):
    """一局值几分：赢 1；没打完看家底差，0.25 到 0.75；输了也看撑了多久，最多 0.2"""
    if g['score'] == 0.5:
        return 0.5 + 0.25 * float(np.tanh(g.get('rich', 0) * (1 if g['seat'] == 0 else -1)))
    return g['score'] if g['score'] else 0.2 * min(g['minutes'], 25) / 25


def main():
    p = argparse.ArgumentParser()
    p.add_argument('out')
    p.add_argument('--atlas', required=True)
    p.add_argument('--map', default='Small')
    p.add_argument('--seat', type=int, default=1)
    p.add_argument('--spots', help='任何一张图的两个出生点，例如 0,1')
    p.add_argument('--name', help='不从 --center 出发，从 目录/打法册.npz 里的这个打法出发')
    p.add_argument('--foe', default='原来的她')
    p.add_argument('--rounds', type=int, default=5)
    p.add_argument('--games', type=int, default=720)
    p.add_argument('--check', type=int, default=200, help='最后每种打几局')
    p.add_argument('--first', type=int, default=600000)
    p.add_argument('--center', help='从这个点出发，不从原来的她出发')
    p.add_argument('--early', type=int, default=4, help='家底差几倍满一分钟就算输；对家底厚的原版要放宽，不然看不出谁撑得更久')
    p.add_argument('--jobs', type=int, default=4)
    p.add_argument('--cloud', type=float, default=0)
    a = p.parse_args()
    os.makedirs(a.out, exist_ok=True)
    hold, M, box, mu = atlas.lock(a.out), atlas.Map(a.atlas), a.out + '/对局.jsonl', threading.Lock()
    R = [json.loads(l) for l in open(box) if l.endswith('\n')] if os.path.exists(box) else []
    wild, van = np.load(panel.TEMPERS), isinstance(panel.FOES[a.foe], int)
    N = arena.names() if a.map == '全部' else [m for m in arena.names() if a.map in m]
    if a.spots:
        N = [m for m in sorted(os.listdir(arena.MAPS)) if a.map in m and m.endswith('.tmx')][:1]
    if a.cloud:
        cloud.SKIP += ['*.buys', '*.fields', '*.grounds', '*.done.csv', '*deeds.csv']
        cloud.start(a.cloud)
    L = open(a.out + '/结果.txt', 'a')
    say = lambda *x: (print(*x, flush=True), print(*x, file=L, flush=True))

    def one(j):
        r, k, z = j
        m, t = N[k % len(N)], a.seat if a.seat < 2 else k // len(N) % 2
        mine = panel.seat(t, general.BRAIN, True, M.options(t, [z])) + [f'-Drwbrain.early={a.early}'], M.genes(z)
        if a.spots:
            mine[0].append(f'-Drwbrain.spots={a.spots}')
        them = ([], None) if van else panel.foe(a.foe, 1 - t, wild)
        g = panel.play((m, a.first + 10000 * r + k, t, mine, them, panel.FOES[a.foe] if van else 0))
        if not g.pop('error'):
            q = dict(r=r, k=k, map=m, seat=t, z=np.asarray(z).tolist(), **g)
            with mu, open(box, 'a') as f:
                f.write(json.dumps(q, ensure_ascii=False) + '\n')
                R.append(q)

    def batch(r, Z):
        have = {q['k'] for q in R if q['r'] == r}
        general.many([(r, k, z) for k, z in enumerate(Z) if k not in have], a.jobs, one)
        return [q for q in R if q['r'] == r]

    size = np.ones(M.dim)  # 每个数大约多大算一步
    size[: M.n] = 3.3
    if M.role is not None:
        size[M.at[1] : M.at[2]], size[M.at[2] : M.at[4]], size[M.at[4] : M.at[5]] = 3.8, 2.0, 0.3
        size[M.at[M.where + 1] :] = 0.5
    c = np.load(a.center)['z'].copy() if a.center else np.load(a.atlas + '/打法册.npz')[a.name].copy() if a.name else M.zero()
    base = c.copy() if a.name else M.zero()
    for r in range(a.rounds):
        t0, rr = time.time(), np.random.default_rng([a.first, r])
        Z = [(world.wander if a.spots else atlas.draw)(rr, M, 18 if r == 0 else 13) for _ in range(a.games)]
        Z = [M.fix(np.round(c + z, 2)) for z in Z]
        G = batch(r, Z)
        # 用到目前为止所有的局，算往哪边挪更容易赢
        X, y = np.array([q['z'] for q in R if q['r'] <= r]) / size, np.array([worth(q) for q in R if q['r'] <= r])
        where = np.array([hash((q['map'], q['seat'])) for q in R if q['r'] <= r])
        for w in set(where):
            y[where == w] -= y[where == w].mean()
        X = X - X.mean(0)
        g = np.linalg.solve(X.T @ X + 100 * np.eye(M.dim), X.T @ y)
        c = c + 6 * g / np.linalg.norm(g) * size
        c = M.fix(c)
        v = np.array([q['score'] for q in G])
        say(
            f'第 {r + 1} 轮：{len(G)} 局，得分 {100 * v.mean():.1f}% ±{196 * v.std() / len(v) ** 0.5:.1f}，'
            f'赢 {(v == 1).sum()} 局，平均撑 {np.mean([q["minutes"] for q in G]):.1f} 分钟；{time.time() - t0:.0f} 秒'
        )
        np.savez(f'{a.out}/点{r + 1}.npz', z=c)
    if M.yes:
        k = slice(M.at[M.where + 1], M.at[M.where + 2])
        c[k] = c[k] > 0.5
    G = batch(100, [c] * a.check + [base] * a.check)
    for name, lo in (('找到的打法', 0), ('照平常打', a.check)):
        q = [x for x in G if lo <= x['k'] < lo + a.check]
        v = np.array([x['score'] for x in q])
        say(f'新题 {name}：{len(v)} 局，赢 {(v == 1).sum()}，得分 {100 * v.mean():.1f}% ±{196 * v.std() / len(v) ** 0.5:.1f}')
    me, us = ([np.array(x['me'] + x['go'], float) for x in G if (x['k'] < a.check) == b and x['me'] and x['go']] for b in (1, 0))
    d = (np.mean(me, 0) - np.mean(us, 0)) / (np.std(us, 0) + 0.3)
    say('和平常比，她改成了：' + atlas_fit.tell(d, 10))
    del hold


if __name__ == '__main__':
    main()
