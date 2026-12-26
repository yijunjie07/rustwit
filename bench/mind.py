#!/usr/bin/env python3
"""练买兵的网络：每局打到底，只看输赢（平局算半分）；每批局只学一遍，留两成局检验是不是背题。
对手：四成原版 AI，三成她自己，三成以前冻结的版本；一半的局要过海。留出的 10 张图、第七期和 340 改从不拿来练。
性格数字（陆路用三代、要过海用小岛解）整局固定，不学；学的是网络本身。
RW_BUILD=…/build bench/mind.py run 目录 --lib 开局库 --rounds 3 --games 2000 --cloud inf    断了用同一条命令接着练
bench/mind.py learn 目录 --round 1 --lr 3e-4 --to 文件    只学一次，比较不同的步子
目录里要先有 轴.npz、打法册.npz、脑0.mind 和 脑0.mind.pt"""

import argparse, collections, gc, os, pickle, shutil, subprocess, sys, tempfile, time

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np

import arena, atlas, cloud, factory, general, grand, panel, records, referee

A, PART, HEAT = 41, (240, 600), 1.0  # 性子在第几秒换段；练习时买兵的随机度：要多试才学得到
OLD = ['App 版', '二代', '三代', '小岛解']  # 陪练里的旧版本
NAMES = ('三代', '小岛解')  # 陆路通的开局、不通的开局各用哪种性子


def end(g, both):
    """只看输赢，平局算半分：和考试的算法一样，不看谁的家底多"""
    return [0.5 if g['result'] == 'draw' else float((g['result'] == 'win') == (g['side'] == t)) for t in (0, 1)]


def tempers(M, B):
    """两种性子：练习用的随机度是考试的好几倍，加在后面的性子要按比例缩小。返回 [(游戏参数, 手写数字, 买兵的性子表)]"""
    out = []
    for n in NAMES:
        z = B[n].copy()
        z[M.at[M.where + 2] + 1 : M.at[M.where + 3]] = 0  # 这几样事实不写进记录，学的时候算不回来，练习时先不用
        genes = dict(q.split('=') for q in M.genes(z).split(','))
        k, opts, table = float(genes['heat']) / HEAT, M.options(0, [z]), None
        for i, o in enumerate(opts):
            if o.startswith('-Drwbrain.whim.0='):
                v = [f'{float(q) * k:.5f}' for q in o.split('=')[1].split(',')]
                table = np.array(v, 'f4').reshape(len(PART) + 1, -1)[:, :A]
                opts[i] = '-Drwbrain.whim.0=' + ','.join(v)
        out.append((opts, ','.join(f'{a}={b}' for a, b in {**genes, 'heat': HEAT}.items()), table))
    return out


def play(j):
    """sides：每边 (游戏参数, 手写数字)，None 是原版；learn：哪几边的选择要拿来学"""
    m, seed, sides, level, spots, learn, tag = j
    me = 1 if sides[0] is None else 0
    van = sides[1 - me] is None
    a = argparse.Namespace(work=tempfile.mkdtemp(prefix='rwm-', dir='/tmp'), min=25)
    a.plan, a.versus = sides[me][1], None if van else sides[1 - me][1]
    x = [
        '-Drwbrain.rows=true',
        '-Drwbrain.fields=true',
        '-Drwbrain.bought=true',
        f'-Drwbrain.guess={general.GUESS}',
        '-Drwbrain.hold=8',
    ]
    x += ['-Drwbrain.early=0', f'-Drwbrain.spots={spots[0]},{spots[1]}'] + [o for q in sides if q for o in q[0]]
    a.extra = lambda _: x
    try:
        g = arena.play((m, seed, me, level, a))
        d = g['dir'] + '/log/team'
        X, C, W = [records.rows(f'{d}{t}.rows.csv') for t in (0, 1)], [[], []], [[], []]
        for t in (0, 1):
            if learn[t] is not None:
                c = records.choices(f'{d}{t}.buys')
                W[t] = [general.Tight(q) for q in grand.fields(f'{d}{t}.fields', len(c))]
                C[t] = [(*q[:3], q[3].copy(), general.Tight(q[4]), learn[t]) for q in c[: len(W[t])]]
        g['who'], g['deeds'], g['tag'] = ['她' if q is not None else '别人' for q in learn], [[], []], tag
        g.pop('stat', None)
        return g, X, C, W
    finally:
        shutil.rmtree(a.work, ignore_errors=True)


def fight(a, r):
    """打第 r 轮的局"""
    M, q = atlas.Map(a.out), np.load(a.out + '/打法册.npz')
    T, wild, g = tempers(M, q), np.load(panel.TEMPERS), np.random.default_rng([a.first, r])
    by = [collections.defaultdict(list), collections.defaultdict(list)]
    for p in factory.library(a.lib):
        if p[3]['line'] > 0.7:  # 两家几乎挨着的不要
            by[int(not p[3]['land'])][p[0]].append(p)
    names, mind, J = [sorted(b) for b in by], f'{a.out}/脑{r - 1}.mind', []

    def her(t, dry):
        o, genes, _ = T[dry]
        o = [v.replace('.0=', f'.{t}=', 1) for v in o]
        return panel.seat(t, mind, True, o), f'{genes},{a.extra}'.strip(',')

    for k in range(a.games):
        w = int(g.random() < a.water)
        m, i, j, *_ = (v := by[w][names[w][int(g.integers(len(names[w])))]])[int(g.integers(len(v)))]
        kind = str(g.choice(['原版', '自己', '旧版'], p=[0.4, 0.3, 0.3]))
        t, level, foe, tag = k % 2, 0, None, kind
        if kind == '原版':
            level = int(g.choice([1, 2, 2]))
            tag = f'原版{(1, 1.4, 1.8)[level]}倍'
        elif kind == '自己':
            foe = her(1 - t, w)
        else:
            tag = OLD[int(g.integers(len(OLD)))]
            foe = panel.foe(tag, 1 - t, wild)
        sides = [her(t, w), foe][:: 1 if t == 0 else -1]
        learn = [w if s == t or kind == '自己' else None for s in (0, 1)]
        J.append((m, a.first + 100000 * r + k, sides, level, (i, j), learn, (tag, w, t)))
    slow = {p[0] for w in by for v in w.values() for p in v if not p[3]['land'] or p[3]['size'] > 1.5}
    cloud.FIRST[0] = lambda cmd: any(x.startswith('maps/skirmish/') and x[14:] in slow for x in cmd)
    return general.many(J, a.jobs, play)


def gains(data, ref, lam):
    """每次选择之后局面变好多少：近的多算、远的少算，最后接上真实胜负"""
    C, V, G = [], [], []
    for n, ts, both, e in referee.games_of(data):
        for t in (0, 1):
            ch = [c for c in data[n][2][t] if c[2] > 0]
            if not ch:
                continue
            v = np.r_[1 / (1 + np.exp(-ref.go(referee.books(both[t], both[1 - t]).astype(np.float32)))), e[t]]
            d = np.diff(v)
            x = np.zeros(len(d) + 1)
            for k in reversed(range(len(d))):
                x[k] = d[k] + lam * x[k + 1]
            C += ch
            V.append(np.interp([c[0] for c in ch], ts, x[:-1]))
            G += [n] * len(ch)
    return C, np.concatenate(V).astype('f4'), np.array(G)


def tell(D, say):
    T = collections.defaultdict(list)
    for g, *_ in D:
        if not g['error'] and g['tag'][0] != '自己':
            tag, w, t = g['tag']
            T[('陆路', '要过海')[w], tag].append(
                0.5 if g['result'] == 'draw' else float((g['result'] == 'win') == (g['side'] == t))
            )
    say('  边试边打：' + '；'.join(f'{w}对{f} {100 * np.mean(v):.0f}%（{len(v)} 局）' for (w, f), v in sorted(T.items())))


def tensors(C, W, i, dev):
    import torch

    m, w = np.array([len(C[k][4]) for k in i]), [W[k] for k in i]
    g = np.zeros((len(i), max(1, max(map(len, w))), grand.T), np.float32)
    c = np.zeros((len(i), m.max(), A), np.float32)
    for k, q in enumerate(i):
        g[k, : len(w[k])] = w[k].open()
        c[k, : m[k]] = C[q][4].open()
    f = lambda v: torch.from_numpy(v).to(dev)
    s = np.array([C[k][3] for k in i], np.float32) / 100
    return f(g / 32), f(np.array([len(q) for q in w])), f(s), f(c / 100), f(m)


def learn(a, r, start, to, lr, say):
    """学一遍，不回头；没练过的两成局上是不是也变好，才算学到了"""
    import torch

    os.nice(8)
    dev, t0 = 'mps' if torch.backends.mps.is_available() else 'cpu', time.time()
    referee.end, referee.say = end, say
    D, rr = pickle.load(open(f'{a.out}/局{r}.pkl', 'rb')), np.random.default_rng(r)
    data = [(g, X, [[(*c, w) for c, w in zip(C[t], W[t])] for t in (0, 1)], '') for g, X, C, W in D if not g['error']]
    del D
    # 裁判只评它没学过的那一半对局，免得自己给自己打分
    C, V, G = [], [], []
    order = rr.permutation(len(data))
    for h in (0, 1):
        mine, other = [data[k] for k in order[h::2]], [data[k] for k in order[1 - h :: 2]]
        c, v, g = gains(mine, referee.judge(other), a.lam)
        C, V, G = C + c, V + [v], G + [2 * g + h]
    V, G, n = np.concatenate(V), np.concatenate(G), len(data)
    del data
    gc.collect()
    W = [c[6] for c in C]
    M, q = atlas.Map(a.out), np.load(a.out + '/打法册.npz')
    B = torch.from_numpy(np.stack([t[2] for t in tempers(M, q)])).to(dev)
    part = torch.from_numpy(np.searchsorted(PART, [c[0] for c in C], side='right')).to(dev)
    dry = torch.from_numpy(np.array([c[5] for c in C])).to(dev)
    u = np.unique(G)
    test = np.isin(G, rr.choice(u, len(u) // 5, replace=False))
    ids, val = np.where(~test)[0], np.where(test)[0]
    Z = np.clip((V - V[ids].mean()) / (V[ids].std() + 1e-6), -3, 3)
    Z = torch.from_numpy(((Z - Z[ids].mean()) / Z[ids].std()).astype('f4')).to(dev)
    took = torch.from_numpy(np.array([c[1] for c in C], 'i8')).to(dev)
    mind = grand.load(start, dev)

    def odds(i):
        g, k, x, c, m = tensors(C, W, i, dev)
        j = torch.from_numpy(i).to(dev)
        return torch.log_softmax(mind(g, k, x, c, m)[0] / HEAT + (c * B[dry[j], part[j]][:, None]).sum(2), 1)

    def sure():
        P = torch.zeros(len(C), device=dev)
        with torch.no_grad():
            for i in grand.batches(C, W, np.arange(len(C)), 1024):
                j = torch.from_numpy(i).to(dev)
                P[j] = odds(i).gather(1, took[j, None])[:, 0]
        return P

    P0 = sure()
    gap = np.abs(P0.exp().cpu().numpy() - np.array([c[2] for c in C]))
    say(f'  {n} 局，{len(C)} 次选择；概率核对：中间差 {np.median(gap):.4f}，最差的百分之一差 {np.quantile(gap, 0.99):.4f}')
    if np.median(gap) > 0.005 or np.quantile(gap, 0.99) > 0.08:
        say('!! 停下：学习时算的概率和游戏里的对不上')
        sys.exit(3)

    def direction(p):
        mind.zero_grad()
        if not len(p):
            return np.zeros(sum(q.numel() for k, q in mind.named_parameters() if not k.startswith('worth')), 'f4')
        for i in grand.batches(C, W, p, 1024):
            j = torch.from_numpy(i).to(dev)
            (-(odds(i).gather(1, took[j, None])[:, 0] * Z[j]).sum()).backward()
        return torch.cat([p.grad.flatten() for p in mind.parameters() if p.grad is not None]).cpu().numpy()

    fold, cut = (rr.permutation(len(u)) % 16)[np.searchsorted(u, G)], []
    way = np.array([direction(ids[fold[ids] == k]) for k in range(16)])
    for _ in range(200):
        o = rr.permutation(16)
        x, y = way[o[:8]].sum(0), way[o[8:]].sum(0)
        cut.append(x @ y / (np.linalg.norm(x) * np.linalg.norm(y) + 1e-9))
    mind.zero_grad()
    op, kl, en = torch.optim.Adam(mind.parameters(), lr=lr, eps=1e-5), [], []
    for i in grand.batches(C, W, ids, 512, rr):
        j = torch.from_numpy(i).to(dev)
        l = odds(i)
        d = l.gather(1, took[j, None])[:, 0] - P0[j]
        q, e = d.exp(), -(l.exp() * l.clamp(min=-30)).sum(1).mean()
        loss = -torch.min(q * Z[j], q.clamp(0.8, 1.2) * Z[j]).mean() - 0.01 * e
        op.zero_grad()
        loss.backward()
        torch.nn.utils.clip_grad_norm_(mind.parameters(), 0.5)
        op.step()
        kl.append((d.detach().exp() - 1 - d.detach()).mean())
        en.append(e.detach())
        if len(kl) % 20 == 0 and torch.stack(kl[-20:]).mean().item() > 0.03:
            say('  改得太多，提前收手')
            break
    up = ((sure() - P0).exp().clamp(max=5) - 1) * Z
    up = up.cpu().numpy()

    def better(p):
        s = np.bincount(np.searchsorted(u, G[p]), up[p], len(u))
        s = s[np.isin(u, G[p])]
        return s.mean() / (s.std() / len(s) ** 0.5), 1e3 * up[p].mean()

    (t1, g1), (t2, g2) = better(ids), better(val)
    grand.store(mind.cpu(), to)
    say(
        f'  学 {time.time() - t0:.0f} 秒（步子 {lr:g}）：两半方向相似 {np.mean(cut):.2f}，改动 {torch.stack(kl[-20:]).mean().item():.4f}，犹豫 '
        f'{torch.stack(en).mean().item():.2f}；练过的局变好 {g1:.1f}/千（t = {t1:.1f}），没练过的局 {g2:.1f}/千（t = {t2:.1f}）'
    )
    return t2


def main():
    p = argparse.ArgumentParser()
    p.add_argument('what', choices=['run', 'learn'])
    p.add_argument('out')
    p.add_argument('--lib')
    p.add_argument('--rounds', type=int, default=3)
    p.add_argument('--games', type=int, default=2000)
    p.add_argument('--water', type=float, default=0.5)
    p.add_argument('--extra', default='', help='她另加的数字，例如 seas=1')
    p.add_argument('--first', type=int, default=8000000)
    p.add_argument('--lr', type=float, default=1e-4)
    p.add_argument('--lam', type=float, default=0.7)
    p.add_argument('--round', type=int, default=1)
    p.add_argument('--to')
    p.add_argument('--jobs', type=int, default=4)
    p.add_argument('--cloud', type=float, default=0)
    a = p.parse_args()
    a.out = os.path.abspath(a.out)

    def say(*x):
        with open(a.out + '/结果.txt', 'a') as f:
            print(*x, file=f)
        print(*x, flush=True)

    mind = lambda r: f'{a.out}/脑{r}.mind'
    if a.what == 'learn':
        learn(a, a.round, mind(a.round - 1), a.to or mind(a.round), a.lr, say)
        return
    hold = atlas.lock(a.out)
    if a.cloud:
        cloud.SKIP += ['*.orders', '*.grounds', '*.done.csv', '*deeds.csv']
        cloud.start(a.cloud)
    for r in range(1, a.rounds + 1):
        box = f'{a.out}/局{r}.pkl'
        if not os.path.exists(box):
            t0, D = time.time(), fight(a, r)
            say(f'第 {r} 轮：{len(D)} 局 {time.time() - t0:.0f} 秒，没打完或出错 {sum(bool(q[0]["error"]) for q in D)}')
            tell(D, say)
            with open(box + '.tmp', 'wb') as f:
                pickle.dump(D, f, protocol=5)
            os.replace(box + '.tmp', box)
            del D
            gc.collect()
        if not os.path.exists(mind(r) + '.pt'):
            c = [
                sys.executable,
                os.path.abspath(__file__),
                'learn',
                a.out,
                '--round',
                str(r),
                '--lr',
                str(a.lr),
                '--lam',
                str(a.lam),
            ]
            if subprocess.call(c):
                sys.exit(1)
    del hold


if __name__ == '__main__':
    main()
