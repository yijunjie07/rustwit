#!/usr/bin/env python3
"""开局库：任何一张图、任意两个出生点。先看地形，算出开局就公开的朴素事实；不打仗。
用法：RW_BUILD=…/build bench/starts.py 目录        每张图看一次（约一分钟），存成 目录/开局.json
事实（都从我方看，0 号位和 1 号位各一份）：两家走路多远、直线多远、陆路通不通、离我近的矿、离对方近的矿、差不多远的矿、
最近几口矿双方差多少、地图多大、水有多少"""

import collections, heapq, itertools, json, os, re, shutil, subprocess, sys, tempfile

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np

import arena

CELL = 40


def dump(m):
    """一张图：大小、各出生点的指挥中心、矿点、地面（一格 40 像素）"""
    d = tempfile.mkdtemp(prefix='rwo-', dir='/tmp')
    try:
        for x in os.listdir(arena.P + '/.game'):
            os.symlink(f'{arena.P}/.game/{x}', f'{d}/{x}')
        cmd = [
            arena.JAVA,
            '-Xmx900m',
            '-XX:+UseSerialGC',
            '-XX:TieredStopAtLevel=1',
            '--add-opens',
            'java.base/java.lang=ALL-UNNAMED',
        ]
        cmd += ['-Drwbrain.sync=true', '-Drwbrain.teams=none', '-cp', f'{arena.BUILD}/arena:game-lib.jar:libs/*']
        o = subprocess.run(
            [*cmd, 'rwbrain.arena.Openings', 'maps/skirmish/' + m], cwd=d, capture_output=True, text=True, timeout=120
        )
        o = o.stdout
    finally:
        shutil.rmtree(d, ignore_errors=True)
    size = re.search(r'^MAP (\d+) (\d+)', o, re.M)
    if not size:
        return None
    at = {int(k): (int(x), int(y)) for k, x, y in re.findall(r'^AT (\d+) commandCenter (\d+) (\d+)', o, re.M)}
    pools = [(int(x), int(y)) for x, y in re.findall(r'^POOL (\d+) (\d+)', o, re.M)]
    return dict(map=m, size=[int(size[1]), int(size[2])], at=at, pools=pools, ground=re.findall(r'^GROUND (\S+)', o, re.M))


def walk(G, at, ok='.'):
    """从一点走到每一格最少多远（像素）；走不到是无穷"""
    H, W = len(G), len(G[0])
    D = np.full((H, W), np.inf)
    y, x = min(H - 1, int(at[1] / CELL)), min(W - 1, int(at[0] / CELL))
    D[y, x], Q = 0, [(0.0, y, x)]
    while Q:
        d, y, x = heapq.heappop(Q)
        if d > D[y, x]:
            continue
        for i, j in ((0, 1), (1, 0), (0, -1), (-1, 0), (1, 1), (1, -1), (-1, 1), (-1, -1)):
            a, b = y + i, x + j
            if 0 <= a < H and 0 <= b < W and G[a][b] in ok:
                e = d + CELL * (1.414 if i and j else 1)
                if e < D[a, b]:
                    D[a, b] = e
                    heapq.heappush(Q, (e, a, b))
    return D


def near(D, p):
    """走到这个点旁边有多远（点本身可能是建筑，走不进去）"""
    y, x = int(p[1] / CELL), int(p[0] / CELL)
    return float(D[max(0, y - 2) : y + 3, max(0, x - 2) : x + 3].min())


def facts(q, i, j, D, V):
    """i 看 j：开局就公开的事实。D、V：从各出生点走陆路、开气垫（水陆都行）能到哪"""
    a, b = q['at'][i], q['at'][j]
    way, line = near(D[i], b), float(np.hypot(a[0] - b[0], a[1] - b[1]))
    A, B = (np.array([near(D[k], p) for p in q['pools']]) for k in (i, j))
    ok = np.isfinite(np.minimum(A, B))
    A, B = np.minimum(A[ok], 9000), np.minimum(B[ok], 9000)
    d, first = (B - A) / 1000, lambda V, n: np.sort(V)[: n + 1].tolist()
    return dict(
        way=min(way, 9000) / 1000,
        line=line / 1000,
        land=float(np.isfinite(way)),
        hover=float(np.isfinite(near(V[i], b))),
        mine=float((d > 0.4).sum()),
        theirs=float((d < -0.4).sum()),
        middle=float((abs(d) <= 0.4).sum()),
        near=[round((y - x) / 1000, 3) for x, y in zip(first(A, 4), first(B, 4))],  # 第几近的矿，我比对方近多少
        size=q['size'][0] * q['size'][1] / 1e7,
        water=float(np.mean([c == '~' for r in q['ground'] for c in r])),
    )


def main():
    out, L = sys.argv[1], []
    os.makedirs(out, exist_ok=True)
    from concurrent.futures import ThreadPoolExecutor

    N = sorted(m for m in os.listdir(arena.MAPS) if m.endswith('.tmx'))
    with ThreadPoolExecutor(4) as ex:
        for q in ex.map(dump, N):
            if not q or len(q['at']) < 2 or not q['ground']:
                print('读不出：', q and q['map'])
                continue
            D, V = ({k: walk(q['ground'], p, ok) for k, p in q['at'].items()} for ok in ('.', '.~'))
            q['pairs'] = [
                dict(spots=[i, j], me=facts(q, i, j, D, V), foe=facts(q, j, i, D, V))
                for i, j in itertools.combinations(sorted(q['at']), 2)
            ]
            L.append(q)
            w = [p['me']['way'] for p in q['pairs']]
            print(
                f'{q["map"][:34]:<36}{q["size"]} 出生点 {len(q["at"])} 矿 {len(q["pools"])} 开局 {len(w)}，走路 {min(w):.1f}–{max(w):.1f}，陆路通 {sum(p["me"]["land"] for p in q["pairs"]):.0f}，气垫通 {sum(p["me"]["hover"] for p in q["pairs"]):.0f}',
                flush=True,
            )
    json.dump(L, open(out + '/开局.json', 'w'), ensure_ascii=False)
    c = collections.Counter()
    for q in L:
        c['图'] += 1
        c['开局'] += len(q['pairs'])
        c['陆路通的'] += sum(p['me']['land'] > 0 for p in q['pairs'])
    print(dict(c))


if __name__ == '__main__':
    main()
