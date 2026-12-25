#!/usr/bin/env python3
"""战略地图：整局的打法是一个点，看哪里强、在哪种地图上强、谁克谁、有多少种一样好的打法。
打法不起名字、不由人写：从两万局随机性子里，自动找出“真正会改变行为”的那些方向（轴），只在这些方向上大胆试。
（2026-12-26 查出：不改变行为的方向只会添乱，让她变弱；改变行为的方向没有测到代价。以前把两种混在一起，才以为越不一样越弱。）
bench/atlas.py axes 目录 --src 海选目录            找轴，存成 目录/轴.npz
bench/atlas.py play 目录 --games 9000 --cloud inf   双方各随机抽一种打法对打，逐局存；断了用同一条命令接着打
bench/atlas.py fit 目录                             画地图，并在没用过的局上检验；存 目录/地图.npz
play 加 --switch：每局中途换两次打法，时间随机，另存换的时候各自的处境：用来学“什么局面该换成什么打法”
play 加 --center 点.npz：不从原来的她出发，从这个点出发试
要用冻结的程序：RW_BUILD=…/build"""

import argparse, fcntl, json, os, sys, threading, time

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np

import arena, cloud, foster, general, records

BLOCKS = [(0, 41), (41, 123), (123, 161), (161, 237)]  # 买兵开局、买兵以后、指挥开局、指挥以后
GENES = (
    ('wing', 2400, 0.8),
    ('wingRisk', 0.45, 0.6),
)  # 飞机攒多少才出门、敢冒多大险：手写的数字，也交给她试（倍数的对数，一格多大）


def games(src):
    """海选到决赛的全部对局：谁、得分、图和出生点、造什么、怎么走"""
    G = []
    for f in ('海选', '海选补', '复赛', '决赛'):
        for l in open(f'{src}/{f}.jsonl'):
            r = json.loads(l)
            if not r['error'] and isinstance(r['key'][0], int) and r.get('me'):
                G.append(r)
    return G


def axes(out, src, n=20):
    W = np.load(src + '/性子.npz')['W'].astype(float)
    G, sd = games(src), W.std(0) + 1e-9
    X, who = W / sd, np.array([g['key'][0] for g in G])
    spots = sorted({(g['key'][1], g['key'][3]) for g in G})
    D = np.eye(len(spots))[[spots.index((g['key'][1], g['key'][3])) for g in G]]
    N = np.bincount(who, minlength=len(W)).astype(float)
    y = np.array([g['score'] for g in G])
    # 每个性子的平均行为，减去地图和出生点的影响，以一局的波动为 1
    Y = np.array([g['me'] + (g.get('go') or [np.nan] * 43) for g in G], float)
    M = np.zeros((len(W), Y.shape[1]))
    for k in range(Y.shape[1]):
        ok = ~np.isnan(Y[:, k])
        v = Y[ok, k] - D[ok] @ np.linalg.lstsq(D[ok], Y[ok, k], rcond=None)[0]
        M[:, k] = np.bincount(who[ok], v / (v.std() + 1e-9), len(W)) / np.maximum(np.bincount(who[ok], minlength=len(W)), 1)
    w = N**0.5
    K = X * w[:, None]
    U, s, _ = np.linalg.svd(np.linalg.solve(K.T @ K + 1e4 * np.eye(len(sd)), K.T @ (M * w[:, None])), full_matrices=False)
    # 另加 4 条：两万局里算出来“更容易赢”的方向，分成四块
    i, r = np.where(N > 0)[0], np.linalg.norm(X, axis=1)
    m = np.bincount(who, y, len(W))[i] / N[i]
    B = np.c_[np.ones(len(i)), r[i], r[i] ** 2] * w[i, None]
    rest = m * w[i] - B @ np.linalg.lstsq(B, m * w[i], rcond=None)[0]
    c = np.linalg.solve(K[i].T @ K[i] + 1e4 * np.eye(len(sd)), K[i].T @ rest)
    C = np.zeros((len(sd), len(BLOCKS)))
    for j, (a, b) in enumerate(BLOCKS):
        C[a:b, j] = c[a:b] / np.linalg.norm(c[a:b])
    Q = np.linalg.qr(np.hstack([C, U[:, :n]]))[0]
    Q *= np.sign((Q * np.hstack([C, U[:, :n]])).sum(0))
    os.makedirs(out, exist_ok=True)
    np.savez(out + '/轴.npz', axes=Q, sd=sd, good=c, first=len(BLOCKS))
    print(
        f'{len(G)} 局，{len(i)} 个性子 → {Q.shape[1]} 条轴；前 {n} 个行为方向占行为变化的 {100 * (s[:n] ** 2).sum() / (s**2).sum():.0f}%'
    )


class Map:
    """打法（一个点 z）↔ 游戏里的性子"""

    def __init__(s, out):
        q = np.load(out + '/轴.npz')
        s.Q, s.sd = q['axes'], q['sd']
        s.n = s.Q.shape[1]
        s.dim = s.n + len(GENES)

    def whim(s, z):
        return np.round((s.Q @ np.asarray(z)[: s.n]) * s.sd, 2)

    def genes(s, z):
        return ','.join(f'{g}={base * 2 ** (step * v):.4g}' for (g, base, step), v in zip(GENES, np.asarray(z)[s.n :]))

    def side(s, z, brain=None):
        return brain or general.BRAIN, s.whim(z), s.genes(z)

    def back(s, w):
        """性子 → 最近的点（飞机的两个数当作没改）"""
        return np.r_[s.Q.T @ (np.asarray(w, float) / s.sd), np.zeros(len(GENES))]


def draw(r, dim, far):
    """一种随机的打法：方向随便，走多远也随便；一成是原来的她"""
    if r.random() < 0.1:
        return np.zeros(dim)
    v = r.normal(size=dim)
    v[: dim - len(GENES)] *= far * r.random() ** 0.5 / np.linalg.norm(v[: dim - len(GENES)])
    return np.round(v, 2)


def switching(r):
    """一局里什么时候换打法（秒）：第一次 1.5 到 8 分钟，第二次再过 1.5 到 6 分钟"""
    a = int(r.integers(90, 481))
    return [a, a + int(r.integers(90, 361))]


def script(M, t, plans, cuts):
    """第 t 边先后用几种打法：性子本来分三段（4 分钟、10 分钟换段），和换打法的时间合在一起切开"""
    edge = sorted({240, 600, *cuts})
    V, buy, go = [foster.scaled(M.whim(z), 0.3) for z in plans], [], []
    for a in [0, *edge]:
        w, p = V[sum(a >= c for c in cuts)], (a >= 240) + (a >= 600)
        buy += list(w[41 * p : 41 * (p + 1)])
        go += list(w[123 + 38 * p : 123 + 38 * (p + 1)])
    f = lambda v: ','.join(f'{q:.4g}' for q in v)
    return [f'-Drwbrain.cuts.{t}=' + ','.join(map(str, edge)), f'-Drwbrain.whim.{t}={f(buy)}', f'-Drwbrain.urge.{t}={f(go)}']


def scene(X, cuts):
    """换打法那一刻她自己知道的处境（records 里每 30 秒一行）"""
    if not len(X):
        return None
    i = [max(0, int(np.searchsorted(X[:, 0], c, side='right')) - 1) for c in cuts]
    return [[round(float(v), 2) for v in X[k][records.H :]] if X[-1, 0] >= c - 30 else None for k, c in zip(i, cuts)]


def lock(out):
    f = open(out + '/锁', 'a')
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        sys.exit('!! 已经有一份在跑了')
    return f


def play(out, n, first, far, jobs, switch=False, center=None):
    M, N, hold, mu, box = Map(out), arena.names(), lock(out), threading.Lock(), out + '/对局.jsonl'
    done = {json.loads(l)['k'] for l in open(box) if l.endswith('\n')} if os.path.exists(box) else set()

    def one(k):
        r = np.random.default_rng([first, k])
        c = np.zeros(M.dim) if center is None else center
        m, more = N[k % len(N)], {}
        if switch:
            z = [[np.round(c + draw(r, M.dim, far), 2) for _ in range(3)] for _ in (0, 1)]
            cuts = [switching(r) for _ in (0, 1)]
            x = sum((script(M, t, z[t], cuts[t]) for t in (0, 1)), [])
            g = foster.play((m, first + k, [(general.BRAIN, None, M.genes(z[t][0])) for t in (0, 1)], 0.3, (0, 0), x))
            if not g['error']:
                more = dict(cuts=cuts, scene=[scene(g['rows'][t], cuts[t]) for t in (0, 1)])
        else:
            z = [np.round(c + draw(r, M.dim, far), 2) for _ in (0, 1)]
            g = foster.play((m, first + k, [M.side(q) for q in z], 0.3, (0, 0)))
        if g['error']:
            return 0
        win = {'win': 1.0, 'loss': 0.0}.get(g['result'], 0.5)
        q = dict(k=k, map=m, z=[np.asarray(v).tolist() for v in z], win=win, me=g['me'], go=g['go'], **more)
        with mu, open(box, 'a') as f:
            f.write(json.dumps(q, ensure_ascii=False) + '\n')
        return 1

    todo, t0 = [k for k in range(n) if k not in done], time.time()
    for k in range(0, len(todo), 1800):  # 每局占一个线程，一次几千局 Mac 开不了
        ok = sum(general.many(todo[k : k + 1800], jobs, one))
        print(f'{len(done) + k + len(todo[k : k + 1800])}/{n} 局，这一批能用 {ok}，{time.time() - t0:.0f} 秒', flush=True)
    del hold


def main():
    p = argparse.ArgumentParser()
    p.add_argument('what', choices=['axes', 'play', 'fit'])
    p.add_argument('out')
    p.add_argument('--src')
    p.add_argument('--games', type=int, default=9000)
    p.add_argument('--first', type=int, default=300000)
    p.add_argument('--far', type=float, default=15, help='离原来的她最远多少')
    p.add_argument('--switch', action='store_true')
    p.add_argument('--center')
    p.add_argument('--jobs', type=int, default=4)
    p.add_argument('--cloud', type=float, default=0)
    a = p.parse_args()
    if a.what == 'axes':
        return axes(a.out, a.src)
    if a.what == 'play':
        if a.cloud:
            cloud.SKIP += ['*.buys', '*.fields', '*.grounds', '*.done.csv', '*deeds.csv']
            cloud.start(a.cloud)
        return play(a.out, a.games, a.first, a.far, a.jobs, a.switch, np.load(a.center)['z'] if a.center else None)
    import atlas_fit

    atlas_fit.fit(a.out)


if __name__ == '__main__':
    main()
