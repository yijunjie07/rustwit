#!/usr/bin/env python3
"""练买兵的网络：每局打到底，只看输赢（平局算半分）；每批局只学一遍，留两成局检验是不是背题。
对手：四成原版 AI，三成她自己，三成以前冻结的版本；一半的局要过海。留出的 10 张图、第七期和 340 改从不拿来练。
性格数字（陆路用三代、要过海用小岛解）整局固定，不学；学的是网络本身。
RW_BUILD=…/build bench/mind.py run 目录 --lib 开局库 --rounds 3 --games 2000 --cloud inf    断了用同一条命令接着练
bench/mind.py learn 目录 --round 1 --tries 3e-4:1:0,3e-4:1:1 --to 文件    只学一次，比较不同的学法
目录里要先有 轴.npz、打法册.npz、脑0.mind 和 脑0.mind.pt"""

import argparse, collections, gc, os, pickle, shutil, subprocess, sys, tempfile, time

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np

import arena, atlas, cloud, factory, general, grand, panel, records, referee

A, COST, PART, HEAT = (
    41,
    5,
    (240, 600),
    1.0,
)  # COST：选项的第几样事实是“价钱 ÷ 手里的钱”；性子在第几秒换段；练习时买兵的随机度：要多试才学得到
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
    x += [f'-Drwbrain.mind.{t}=fixed' for t in (0, 1)]  # 原版那一方也要记家底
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


def curves(data):
    """每一局、每一边：每 30 秒的局势和最后的结果。原版那边没有记录的局，就只看她自己这一边。
    返回 [(第几局, 哪边, 时间, 局势, 结果, 是不是两边都有)]"""
    r = []
    for n, (g, X, C, _) in enumerate(data):
        e = end(g, None)
        if min(map(len, X)) > 3:
            T = [{int(x): i for i, x in enumerate(q[:, 0])} for q in X]
            ts = np.array(sorted(set(T[0]) & set(T[1])))
            b = [X[t][[T[t][x] for x in ts]] for t in (0, 1)]
            r += [(n, t, ts, referee.books(b[t], b[1 - t]).astype('f4'), e[t], True) for t in (0, 1)]
        else:
            r += [(n, t, X[t][:, 0], X[t][:, referee.H :].astype('f4'), e[t], False) for t in (0, 1) if len(X[t]) > 3]
    return r


def judge(L, say):
    """裁判：看局势估计最后得几分"""
    X, Y = np.vstack([q[3] for q in L]), np.concatenate([np.full(len(q[2]), q[4]) for q in L]).astype('f4')
    G, r = np.concatenate([np.full(len(q[2]), q[0]) for q in L]), np.random.default_rng(5)
    net = referee.Net(X.shape[1], [48], 1)
    net.mu, net.sd = X.mean(0), X.std(0) + 1e-3
    u = np.unique(G)
    val = np.isin(G, r.choice(u, max(1, len(u) // 6), replace=False))
    tr, va, best, last = np.where(~val)[0], np.where(val)[0], (9, None), 0
    for ep in range(25):
        r.shuffle(tr)
        for k in range(0, len(tr), 512):
            i = tr[k : k + 512]
            net.back((1 / (1 + np.exp(-net.go(X[i]))) - Y[i]) / len(i), 0.002)
        z = net.go(X[va])
        l = float(np.mean(np.log1p(np.exp(-np.abs(z))) + np.maximum(z, 0) - Y[va] * z))
        if l < best[0] - 2e-4:
            best, last = (l, net.copy()), ep
        elif ep - last > 3:
            break
    y = Y[tr].mean()
    base = -np.mean(Y[va] * np.log(y) + (1 - Y[va]) * np.log(1 - y))
    say(f'  裁判（{"看两边" if L[0][5] else "只看自己"}，{len(u)} 局）：误差 {best[0]:.3f}，不看局势 {base:.3f}')
    return best[1]


def gains(data, lam, say):
    """每次选择之后局面变好多少：近的多算、远的少算，最后接上真实胜负。裁判只评它没学过的那一半对局。
    另外算一份假功劳：选择之前 3 分钟局面变了多少。这不可能是这次选择的功劳，拿它学也“变好”，就说明尺子有毛病"""
    L, C, V, F, G = curves(data), [], [], [], []
    half = np.random.default_rng(3).permutation(len(data)) % 2
    for two in (True, False):
        for h in (0, 1):
            mine, other = [[q for q in L if q[5] == two and (half[q[0]] == h) == w] for w in (True, False)]
            if not mine:
                continue
            ref = judge(other, say)
            for n, t, ts, X, e, _ in mine:
                ch = [c for c in data[n][2][t] if c[2] > 0]
                if not ch:
                    continue
                v = 1 / (1 + np.exp(-ref.go(X)))
                d, x, at = np.diff(np.r_[v, e]), np.zeros(len(v) + 1), np.array([c[0] for c in ch])
                for k in reversed(range(len(d))):
                    x[k] = d[k] + lam * x[k + 1]
                C += ch
                V.append(np.interp(at, ts, x[:-1]))
                F.append(np.interp(at, ts, v) - np.interp(at - 180, ts, v))
                G += [n] * len(ch)
    return C, np.concatenate(V).astype('f4'), np.concatenate(F).astype('f4'), np.array(G)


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


def learn(a, r, start, to, tries, say):
    """学一遍，不回头；没练过的两成局上是不是也变好，才算学到了。tries：[(步子, 只和买得起的比, 用假功劳)]，存第一个"""
    import torch

    os.nice(8)
    dev, t0 = 'mps' if torch.backends.mps.is_available() else 'cpu', time.time()
    D, rr = pickle.load(open(f'{a.out}/局{r}.pkl', 'rb')), np.random.default_rng(r)
    data = [(g, X, [[(*c, w) for c, w in zip(C[t], W[t])] for t in (0, 1)], '') for g, X, C, W in D if not g['error']]
    del D
    C, V, F, G = gains(data, a.lam, say)
    kinds = [q[0]['tag'][0] for q in data]
    used = collections.Counter(kinds[n] for n in np.unique(G))
    say('  学到的局：' + '，'.join(f'{k} {n}/{kinds.count(k)}' for k, n in sorted(used.items())))
    if set(used) != set(kinds):
        say('!! 停下：有一种对手的局一局都没学到')
        sys.exit(4)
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
    took = torch.from_numpy(np.array([c[1] for c in C], 'i8')).to(dev)
    price = np.array([c[4].open()[c[1], COST] / 100 for c in C], 'f4')
    say(f'  选的时候钱已经够的占 {100 * np.mean(price <= 1):.0f}%')
    # 选的时候钱已经够，就一定马上买：这时选了谁，正好是在买得起的里面按概率抽的。钱不够、等一会儿才买成的，是挑过的，学了会偏
    now = price <= 1
    place = np.array([(c[4].open()[c[1], 1:3] > 0).any() for c in C])

    def run(lr, some, fake, few, save, ids=ids, val=val):
        lean = torch.zeros_like(B, requires_grad=True)  # few：网络不动，只学“每样朴素事实多喜欢一点”，一共 246 个数
        if some:
            ok = now & ~place if some > 1 else now
            ids, val = ids[ok[ids]], val[ok[val]]
        mind, g0 = grand.load(start, dev), np.random.default_rng(100 + r)
        Z = F if fake else V
        Z = np.clip((Z - Z[ids].mean()) / (Z[ids].std() + 1e-6), -3, 3)
        Z = torch.from_numpy(((Z - Z[ids].mean()) / Z[ids].std()).astype('f4')).to(dev)

        def odds(i, some=some):
            g, k, x, c, m = tensors(C, W, i, dev)
            j = torch.from_numpy(i).to(dev)
            with torch.set_grad_enabled(torch.is_grad_enabled() and not few):
                l = mind(g, k, x, c, m)[0] / HEAT
            l = l + (c * (B + lean)[dry[j], part[j]][:, None]).sum(2)
            # 买不起的选了也白选，马上会重新想；真正买成的，是在买得起的里面挑出来的
            return torch.log_softmax(
                l.masked_fill((c[:, :, COST] > 1.001) | (some > 1) & ((c[:, :, 1] > 0) | (c[:, :, 2] > 0)), -1e9) if some else l,
                1,
            )

        def sure(**k):
            P = torch.zeros(len(C), device=dev)
            with torch.no_grad():
                for i in grand.batches(C, W, np.arange(len(C)), 1024):
                    j = torch.from_numpy(i).to(dev)
                    P[j] = odds(i, **k).gather(1, took[j, None])[:, 0]
            return P

        gap = np.abs(sure(some=False).exp().cpu().numpy() - np.array([c[2] for c in C]))
        if np.median(gap) > 0.005 or np.quantile(gap, 0.99) > 0.08:
            say(
                f'!! 停下：学习时算的概率和游戏里的对不上（中间 {np.median(gap):.4f}，最差的百分之一 {np.quantile(gap, 0.99):.4f}）'
            )
            sys.exit(3)
        P0 = sure()
        op, kl, en = torch.optim.Adam([lean] if few else mind.parameters(), lr=lr, eps=1e-5), [], []
        for i in grand.batches(C, W, ids, 512, g0):
            j = torch.from_numpy(i).to(dev)
            l = odds(i)
            d = l.gather(1, took[j, None])[:, 0] - P0[j]
            q, e = d.exp(), -(l.exp() * l.clamp(min=-30)).sum(1).mean()
            loss = -torch.min(q * Z[j], q.clamp(0.8, 1.2) * Z[j]).mean() - 0.01 * e
            op.zero_grad()
            loss.backward()
            torch.nn.utils.clip_grad_norm_([lean] if few else mind.parameters(), 0.5)
            op.step()
            kl.append((d.detach().exp() - 1 - d.detach()).mean())
            en.append(e.detach())
            if len(kl) % 20 == 0 and torch.stack(kl[-20:]).mean().item() > 0.03:
                say('  改得太多，提前收手')
                break
        up = (((sure() - P0).exp().clamp(max=5) - 1) * Z).cpu().numpy()

        def better(p):
            s = np.bincount(np.searchsorted(u, G[p]), up[p], len(u))[np.isin(u, G[p])]
            return f'{1e3 * up[p].mean():.1f}/千（t = {s.mean() / (s.std() / len(s) ** 0.5):.1f}）'

        van = np.isin(G, [n for n in u if kinds[n].startswith('原版')])
        say(
            f'  {"假功劳" if fake else "真功劳"}，{"只和买得起的比" if some else "和所有选项比"}，{"只学 246 个偏好，" if few else ""}步子 {lr:g}：改动 {torch.stack(kl[-20:]).mean().item():.4f}，'
            f'犹豫 {torch.stack(en).mean().item():.2f}；练过的局变好 {better(ids)}，没练过的局 {better(val)}，其中对原版 {better(val[van[val]])}'
        )
        if save and not few:
            grand.store(mind.cpu(), to)
        if few:
            np.save(f'{to}-偏好{int(fake)}.npy', lean.detach().cpu().numpy())

    for k, q in enumerate(tries):
        run(*q, k == 0)
    say(f'  {len(u)} 局，{len(C)} 次选择，学了 {time.time() - t0:.0f} 秒')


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
    p.add_argument('--tries', default='1e-4:1:0,1e-4:1:1', help='步子:只和买得起的比:用假功劳，用逗号隔开；存第一个')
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
        tries = [(float(x), int(y), z == '1', bool(w)) for x, y, z, *w in (q.split(':') for q in a.tries.split(','))]
        learn(a, a.round, mind(a.round - 1), a.to or mind(a.round), tries, say)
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
                '--tries',
                a.tries,
                '--lam',
                str(a.lam),
            ]
            if subprocess.call(c):
                sys.exit(1)
    del hold


if __name__ == '__main__':
    main()
