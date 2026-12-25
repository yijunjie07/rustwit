#!/usr/bin/env python3
"""什么局面该换成什么打法？用 atlas.py play --switch 的局：中途随机换打法，所以“换成它以后输赢变了多少”是干净的因果，不是巧合。
先让裁判看那一刻双方的真实处境，估计这局本来会怎样；剩下的差，再看能不能由“换成了什么打法 × 她自己当时知道的处境”解释。
每一样都只在没学过的局上算数。
用法：bench/when.py 目录[,目录…]    存 目录/局势.npz：开局怎么选、中途怎么选"""

import argparse, json, os, sys, time

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np

import arena, atlas, atlas_fit

LOOK = '钱 一级矿 二级矿 三级矿 工程兵 陆军厂 空军厂 船厂 能造重坦 陆军 空军 船 炮塔 时间 敌陆军 敌空军 敌船 敌炮塔 敌矿 敌工厂 家受威胁 多久没去敌家 陆路通 隔水 空矿 两家距离 地图大小 丢矿 收入 家产'.split()
rng = np.random.default_rng(11)


def load(dirs):
    """每次“决定用什么打法”一条：第几局、哪边、图、座位、第几秒、起作用的量、她知道的、对手知道的、最后赢没赢、这局换不换打法"""
    M, D, n = atlas.Map(dirs[-1]), [], 0
    N = arena.names()
    for d in dirs:
        for l in open(d + '/对局.jsonl'):
            if not l.endswith('\n'):
                continue
            q, n = json.loads(l), n + 1
            for t in (0, 1):
                y, p = q['win'] if t == 0 else 1 - q['win'], q['z'][t]
                many = 'cuts' in q
                fixed = not many or p[0] == p[1]
                D.append(
                    (
                        n,
                        t,
                        N.index(q['map']),
                        0,
                        p[0] if many else p,
                        None,
                        None,
                        y,
                        fixed,
                        (q['z'][1 - t][0] if many else q['z'][1 - t]),
                    )
                )
                if many and not fixed:
                    for j in (0, 1):
                        if q['scene'][t][j]:
                            D.append((n, t, N.index(q['map']), q['cuts'][t][j], p[j + 1], *q['scene'][t][j], y, False, None))
    return M, D


def judge(X, y, game, folds=4):
    """本来会赢的机会：小网络，只给没学过的局打分"""
    import torch

    torch.manual_seed(0)
    torch.set_num_threads(2)
    out, u = np.zeros(len(y)), np.unique(game)
    fold = dict(zip(u, rng.integers(0, folds, len(u))))
    f = np.array([fold[g] for g in game])
    X = (X - X.mean(0)) / (X.std(0) + 1e-6)
    T = lambda a: torch.from_numpy(a.astype('f4'))
    for j in range(folds):
        te, tr = f == j, np.where(f != j)[0]
        val = np.isin(game[tr], rng.permutation(np.unique(game[tr]))[: len(u) // 8])
        a, b = tr[~val], tr[val]
        net = torch.nn.Sequential(torch.nn.Linear(X.shape[1], 64), torch.nn.ReLU(), torch.nn.Dropout(0.2), torch.nn.Linear(64, 1))
        op, best = torch.optim.AdamW(net.parameters(), 2e-3, weight_decay=0.02), (9, None)
        for ep in range(40):
            net.train()
            for i in np.array_split(rng.permutation(a), len(a) // 256 + 1):
                l = torch.nn.functional.binary_cross_entropy_with_logits(net(T(X[i]))[:, 0], T(y[i]))
                op.zero_grad()
                l.backward()
                op.step()
            net.eval()
            with torch.no_grad():
                l = torch.nn.functional.binary_cross_entropy_with_logits(net(T(X[b]))[:, 0], T(y[b])).item()
            if l < best[0] - 1e-4:
                best, last = (l, {k: v.clone() for k, v in net.state_dict().items()}), ep
            elif ep - last > 5:
                break
        net.load_state_dict(best[1])
        net.eval()
        with torch.no_grad():
            out[te] = torch.sigmoid(net(T(X[te]))[:, 0]).numpy()
    return out


def ridge(X, r, lam):
    return np.linalg.solve(X.T @ X + np.diag(lam), X.T @ r)


def held(X, r, lam, game, folds=5):
    """没学过的局上：预测和真实的差有多对得上。返回 每条的好处（误差平方少了多少）"""
    u = np.unique(game)
    f = (
        np.array([dict(zip(u, rng.integers(0, folds, len(u))))[g] for g in game])
        if len(u) < 5
        else rng.integers(0, folds, len(u))[np.searchsorted(u, game)]
    )
    p = np.zeros(len(r))
    for j in range(folds):
        te = f == j
        p[te] = X[te] @ ridge(X[~te], r[~te], lam)
    return r**2 - (r - p) ** 2, p


def tstat(d, game):
    """按局算误差（一局里的几次决定不独立）"""
    s = np.bincount(np.unique(game, return_inverse=True)[1], d)
    return s.sum() / (s.std() * len(s) ** 0.5)


def study(name, E, S, r, game, say):
    """E：起作用的量；S：处境（已经标准化）。先看总的好坏，再看和处境有没有关系"""
    two = lambda e, s: (e[:, :, None] * s[:, None]).reshape(len(e), -1)
    sq = np.hstack([E, E**2 - (E**2).mean(0)])
    L1 = {v: held(sq, r, np.r_[np.full(E.shape[1], v), np.full(E.shape[1], 5 * v)], game)[0] for v in (30, 100, 300, 1000)}
    a = max(L1, key=lambda v: L1[v].sum())
    say(f'{name}：{len(r)} 次决定；打法本身能解释：t = {tstat(L1[a], game):.1f}（收缩 {a}）')
    base = np.r_[np.full(E.shape[1], a), np.full(E.shape[1], 5 * a)]
    X = np.hstack([sq, two(E, S)])
    L2 = {v: held(X, r, np.r_[base, np.full(X.shape[1] - len(base), v)], game)[0] for v in (300, 1000, 3000, 10000, 30000)}
    b = max(L2, key=lambda v: L2[v].sum())
    t = tstat(L2[b] - L1[a], game)
    say(f'    再看处境：又多解释 t = {t:.1f}（收缩 {b}）{"  ← 看局势选是真有用" if t > 2 else ""}')
    lam = np.r_[base, np.full(X.shape[1] - len(base), b)]
    return ridge(X, r, lam), lam, X


def main():
    p = argparse.ArgumentParser()
    p.add_argument('dirs')
    a = p.parse_args()
    dirs, t0 = a.dirs.split(','), time.time()
    M, D = load(dirs)
    out = open(dirs[-1] + '/局势.txt', 'a')
    say = lambda x: (print(x, flush=True), print(x, file=out, flush=True))
    n_map = len(arena.names())
    spot = lambda d: np.eye(2 * n_map)[[2 * q[2] + q[1] for q in d]]
    save = {}
    # 中途换：处境 = 那一刻她知道的；裁判另外能看对手知道的
    mid = [q for q in D if q[5] is not None]
    if mid:
        E = atlas_fit.effect(M, np.array([q[4] for q in mid]))
        mine, theirs = np.array([q[5] for q in mid]), np.array([q[6] for q in mid])
        y, game = np.array([q[7] for q in mid]), np.array([q[0] for q in mid])
        V = judge(np.hstack([mine, theirs, mine - theirs, spot(mid)]), y, game)
        say(
            f'换的那一刻，裁判猜对输赢 {100 * np.mean((V > 0.5) == (y > 0.5)):.0f}%；剩下的波动 {np.std(y - V):.2f}（不看处境是 {y.std():.2f}）'
        )
        mu, sd = mine.mean(0), mine.std(0) + 1e-6
        S = np.clip((mine - mu) / sd, -3, 3)
        w, lam, X = study('中途换打法', E, S, y - V, game, say)
        G = w[2 * E.shape[1] :].reshape(E.shape[1], -1)
        k = np.argsort(-np.abs(G).ravel())[:12]
        names = atlas_fit.names(M)
        say(
            '    最明显的几条：'
            + '；'.join(
                f'{LOOK[i % G.shape[1]]}多时，{names[i // G.shape[1]]} {"更好" if G.ravel()[i] > 0 else "更差"}（{100 * G.ravel()[i]:+.1f}）'
                for i in k
            )
        )
        save.update(mid=w, mid_mu=mu, mid_sd=sd, e2=(E**2).mean(0))
    # 开局选：处境 = 图和座位；从头到尾一种打法的局最干净
    first = [q for q in D if q[3] == 0]
    for name, d in (('从头到尾一种打法', [q for q in first if q[8]]), ('开局选、中途会换', [q for q in first if not q[8]])):
        if len(d) < 400:
            continue
        E, foe = (atlas_fit.effect(M, np.array([q[i] for q in d])) for i in (4, 9))
        y, game, P = np.array([q[7] for q in d]), np.array([q[0] for q in d]), spot(d)
        base = held(P, y - 0.5, np.full(P.shape[1], 5.0), game)[1]
        w, lam, X = study(name, E, P - P.mean(0), y - 0.5 - base, game, say)
        if len(d) == len([q for q in first if q[8]]):
            save.update(start=w)
    np.savez(dirs[-1] + '/局势.npz', **save)
    say(f'{time.time() - t0:.0f} 秒\n')


if __name__ == '__main__':
    main()
