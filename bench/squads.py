#!/usr/bin/env python3
"""按小队记功：指挥的每个命令，看那个小队自己之后是赚是赔。
bench/squads.py play 目录 --games 2000 --cloud inf   她打自己，另外记下每个小队每次下令后打掉多少、损失多少
bench/squads.py check 目录                           先看换命令能不能改变小队的战绩，再看对小队好的命令对全军是不是也好
bench/squads.py learn 目录                           用这些局练一轮，每过一遍存一版：目录/练N.mind
bench/squads.py change 目录 --new 新.mind                 有什么新花样：同一批局面，新版和起点各会派小队去哪里。只看不管，好坏由考试说了算
bench/squads.py exam 新.mind[,更新.mind] --cloud inf    考试：对手写指挥，对起点
play 要用带记录功能的程序：RW_BUILD=…/build"""

import argparse, collections, glob, os, pickle, random, sys, time

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np

import arena, cloud, general, grand, referee

Tight = general.Tight  # 存档里用到
WINDOWS = (15, 30, 60)  # 下令后看多少秒


def fates(d, n):
    """每次下令之后，当时在这个小队里的兵一共打掉多少、损失多少：[次数, 窗口, (打掉, 损失)]"""
    H = collections.defaultdict(list)
    for l in open(d + '/log/hits.csv'):
        sec, u, dealt, lost = l.split(',')
        H[u].append((int(sec), int(dealt), int(lost)))
    H = {u: np.array(v) for u, v in H.items()}
    r = []
    for t in (0, 1):
        z = np.zeros((n[t], len(WINDOWS), 2), 'f4')
        f = f'{d}/log/team{t}.squads.csv'
        L = open(f).read().split('\n')[:-1] if os.path.exists(f) else []
        assert len(L) == n[t], f'小队记录 {len(L)} 行，命令 {n[t]} 次'
        for k, l in enumerate(L):
            sec, *_, us = l.split(',')
            a = int(sec) // 5 * 5 + 5  # 从下一个 5 秒开始算，下令之前的战绩不会混进来
            for u in us.split():
                if u in H:
                    h = H[u]
                    i = np.searchsorted(h[:, 0], [a] + [a + w for w in WINDOWS])
                    for q in range(len(WINDOWS)):
                        z[k, q] += h[i[0] : i[q + 1], 1:].sum(0)
        r.append(z)
    return r


def play(out, n, mind, jobs):
    os.makedirs(out, exist_ok=True)
    N, old = arena.names(), general.read

    def read(d, mine):
        X, R = old(d, mine)
        try:
            return X, (R, fates(d, [len(c) for c, _ in R]))
        except (OSError, AssertionError) as x:
            print('!! 小队记录不对：', x, flush=True)
            return X, (R, None)

    general.read = read
    her = (general.BRAIN, os.path.abspath(mind), f'0.3/{general.HEAT}', '')
    J = [(N[k % len(N)], 800000 + k // len(N), [her, her], ['-Drwbrain.early=4', '-Drwbrain.fates=true']) for k in range(n)]
    t = time.time()

    def one(j):
        g, (R, F) = general.play(j, [True, True])
        g['fates'] = F
        return g, g.pop('rows'), R, ''

    data = general.many(J, jobs, one)
    good = [q for q in data if not q[0]['error'] and q[0]['fates']]
    pickle.dump(good, open(out + '/局.pkl.tmp', 'wb'))
    os.replace(out + '/局.pkl.tmp', out + '/局.pkl')
    print(
        f'{len(good)}/{n} 局能用，{time.time() - t:.0f} 秒，{sum(len(c) for _, _, R, _ in good for c, _ in R)} 次下令', flush=True
    )


def check(out, mind, part):
    import torch
    from whose import DEV, critic

    t0 = time.time()
    L = open(out + '/验证.txt', 'a')

    def say(*x):
        print(f'[{time.time() - t0:.0f} 秒]', *x, flush=True)
        print(*x, file=L, flush=True)

    referee.say = say
    data = [q for f in sorted(glob.glob(out + '/局*.pkl')) for q in pickle.load(open(f, 'rb'))]
    D, W, A, G = general.gains(data, referee.judge(data), [0.3, 0.6])
    Z, E = [], []
    for n, _, _, e in referee.games_of(data):
        for t in (0, 1):
            if data[n][2][t][0]:
                Z.append(data[n][0]['fates'][t])
                E.append(np.full(len(Z[-1]), e[t], 'f4'))
    Z, E = np.concatenate(Z) / 1000, np.concatenate(E)
    assert len(Z) == len(D)
    del data
    r = np.random.default_rng(7)
    keep = np.where(r.random(len(D)) < part)[0]
    D, W, G, A, Z, E = [D[k] for k in keep], [W[k] for k in keep], G[keep], A[:, keep], Z[keep], E[keep]
    say(f'{len(np.unique(G))} 局，{len(D)} 次下令；60 秒里打过仗的占 {100 * (Z[:, -1].sum(1) > 0).mean():.0f}%')
    norm = lambda v: ((v - v.mean()) / (v.std() + 1e-6)).astype('f4')
    local = {f'小队 {w} 秒净赚': norm(np.clip(Z[:, q, 0] - Z[:, q, 1], -5, 5)) for q, w in enumerate(WINDOWS)}
    team = {'全军（近）': A[0], '全军（远）': A[1], '最后输赢': norm(E)}
    goal = {**local, **team}
    X = np.stack([c[3] for c in D]).astype('f4') / 100
    XA = np.hstack([X, np.stack([c[4].open()[c[1]] for c in D]).astype('f4') / 100])
    st = lambda q: (q.mean(0), q.std(0) + 1e-2)
    (mx, sx), (ma, sa) = st(X), st(XA)
    f = lambda q: torch.from_numpy(q.astype('f4')).to(DEV)
    MA, SA = f(ma), f(sa)
    took = np.array([c[1] for c in D])
    net = grand.build(96, 3, S=general.S, A=general.C).to(DEV)
    net.load_state_dict(torch.load(mind + '.pt', map_location=DEV)['net'])
    u = np.unique(G)
    at = np.searchsorted(u, G)
    half = (r.permutation(len(u)) % 2)[at]
    cut = lambda v: np.split(v, np.flatnonzero(np.diff(G[v])) + 1)
    N = {}
    for z in (0, 1):
        ids = np.where(half == z)[0]
        x, xa = (X[ids] - mx) / sx, (XA[ids] - ma) / sa
        g = cut(ids)
        base, Q = {}, {}
        for k, y in goal.items():
            base[k], r1 = critic(x, y[ids], G[ids], z)
            if k in local:
                Q[k], r2 = critic(xa, y[ids], G[ids], z)
                say(f'  第 {z + 1} 半，{k}：只看局势能猜中 {100 * r1:.1f}%，加上选了什么 {100 * r2:.1f}%')
        y = list(local.values())[-1]  # 对照：整局的分数换成别的局的
        m = np.concatenate([y[g[o][np.linspace(0, len(g[o]) - 1, len(q)).astype(int)]] for q, o in zip(g, r.permutation(len(g)))])
        Q['分数打乱（对照）'] = critic(xa, m, G[ids], z)[0]
        N[z] = base, Q
    say('估分员学完，在没学过的局上验证')
    rest = {k: np.zeros(len(D), 'f4') for k in goal}
    adv = {k: np.zeros(len(D), 'f4') for k in N[0][1]}
    with torch.no_grad():
        for z in (0, 1):
            base, Q = N[1 - z]
            ids = np.where(half == z)[0]
            for i in np.array_split(ids, len(ids) // 65536 + 1):
                x = f((X[i] - mx) / sx)
                for k in goal:
                    rest[k][i] = goal[k][i] - base[k](x)[:, 0].cpu().numpy()
            for i in grand.batches(D, W, ids, 2048):
                g, n, x, c, m, _ = general.tensors([D[q] for q in i], [W[q] for q in i], DEV)
                p = torch.softmax(net(g, n, x, c, m)[0] / general.HEAT, 1)
                has = torch.arange(c.shape[1], device=DEV)[None] < m[:, None]
                full = (torch.cat([x[:, None].expand(-1, c.shape[1], -1), c], 2) - MA) / SA
                j = torch.from_numpy(took[i]).to(DEV)[:, None]
                for k, q in Q.items():
                    v = q(full)[..., 0].masked_fill(~has, 0)
                    adv[k][i] = (v.gather(1, j)[:, 0] - (p * v).sum(1)).cpu().numpy()
    pick = r.integers(0, len(u), (2000, len(u)))
    say('表里是斜率（95% 范围，按局算误差）。1 = 估分员说好多少就真好多少，0 = 没用，负数 = 反而有害')
    for k, v in adv.items():
        say(f'{k}：估分员觉得换命令平均差 {v.std():.3f}')
        for y in ([k] if k in goal else []) + list(team):
            up, down = np.bincount(at, v * rest[y], len(u)), np.bincount(at, v * v, len(u))
            lo, hi = np.percentile(up[pick].sum(1) / down[pick].sum(1), [2.5, 97.5])
            say(f'    对 {y}：{up.sum() / down.sum():+.3f}（{lo:+.3f} 到 {hi:+.3f}）{"  ←" if lo > 0 or hi < 0 else ""}')


def learn(out, mind, window, far, trust=0.4, lr=1e-4, curious=0.01):
    """练一轮。估分员只给没学过的那一半局打分；它的话只信四成（check 里量出来的），剩下的看真实结果"""
    import torch
    from whose import DEV, critic

    t0 = time.time()
    L = open(out + '/练习.txt', 'a')

    def say(*x):
        print(f'[{time.time() - t0:.0f} 秒]', *x, flush=True)
        print(*x, file=L, flush=True)

    D, W, G, Z = [], [], [], []
    for f in sorted(glob.glob(out + '/局*.pkl')):
        for g, _, R, _ in pickle.load(open(f, 'rb')):
            for t in (0, 1):
                c, w = R[t]
                D += c
                W += w
                G += [(g['map'], g['seed'])] * len(c)
                Z.append(g['fates'][t][:, WINDOWS.index(window)])
    u, G = np.unique(np.array([f'{m}{k}' for m, k in G]), return_inverse=True)
    Z = np.concatenate(Z)
    y = np.clip((Z[:, 0] - Z[:, 1]) / 1000, -5, 5)
    y = ((y - y.mean()) / y.std()).astype('f4')
    X = np.stack([c[3] for c in D]).astype('f4') / 100
    XA = np.hstack([X, np.stack([c[4].open()[c[1]] for c in D]).astype('f4') / 100])
    ma, sa = XA.mean(0), XA.std(0) + 1e-2
    XA = (XA - ma) / sa
    say(f'{len(u)} 局，{len(D)} 次下令，看小队之后 {window} 秒')
    f = lambda q: torch.from_numpy(np.asarray(q, 'f4')).to(DEV)
    MA, SA = f(ma), f(sa)
    r = np.random.default_rng(11)
    half = (r.permutation(len(u)) % 2)[G]
    Q, base = {}, np.zeros(len(D), 'f4')
    for z in (0, 1):
        ids, other = np.where(half == z)[0], np.where(half != z)[0]
        b, _ = critic(XA[ids][:, : general.S], y[ids], G[ids], z)
        Q[z], good = critic(XA[ids], y[ids], G[ids], z)
        with torch.no_grad():
            base[other] = torch.cat([b(f(XA[i][:, : general.S]))[:, 0] for i in np.array_split(other, 20)]).cpu().numpy()
        say(f'  估分员 {z + 1}：能猜中 {100 * good:.1f}%')
    del X, XA
    rest, side = f(y - base), torch.from_numpy(half).to(DEV)
    took = torch.from_numpy(np.array([c[1] for c in D], 'i8')).to(DEV)
    net = grand.build(96, 3, S=general.S, A=general.C).to(DEV)
    net.load_state_dict(torch.load(mind + '.pt', map_location=DEV)['net'])
    par = [q for m, q in net.named_parameters() if not m.startswith('worth')]

    def look(i):
        """这一批的把握，和估分员给每个选择打的分"""
        j = torch.from_numpy(i).to(DEV)
        g, n, x, c, m, _ = general.tensors([D[q] for q in i], [W[q] for q in i], DEV)
        with torch.no_grad():
            full = (torch.cat([x[:, None].expand(-1, c.shape[1], -1), c], 2) - MA) / SA
            v = torch.where(side[j, None] == 0, Q[1](full)[..., 0], Q[0](full)[..., 0])
            v = trust * v.masked_fill(torch.arange(c.shape[1], device=DEV)[None] >= m[:, None], 0)
        return j, torch.log_softmax(net(g, n, x, c, m)[0] / general.HEAT, 1), v

    # 起点的把握；顺便按局分 16 份，看各份觉得该往哪改像不像
    P0, A0, way = torch.zeros(len(D), device=DEV), torch.zeros(len(D), device=DEV), []
    fold, ids = (r.permutation(len(u)) % 16)[G], np.arange(len(D))
    for k in range(16):
        total = None
        for i in grand.batches(D, W, ids[fold == k], 1024):
            j, l, v = look(i)
            lp, p = l.gather(1, took[j, None])[:, 0], l.exp()
            with torch.no_grad():
                P0[j] = lp.detach()
                A0[j] = v.gather(1, took[j, None])[:, 0] - (p * v).sum(1)
            z = torch.autograd.grad((p * v).sum() + (lp * (rest[j] - A0[j])).sum(), par)
            z = torch.cat([q.flatten() for q in z])
            total = z if total is None else total + z
        way.append(total.cpu().numpy())
        if DEV == 'mps':
            torch.mps.empty_cache()
    way, like = np.array(way), []
    for _ in range(200):
        o = r.permutation(16)
        a, b = way[o[:8]].sum(0), way[o[8:]].sum(0)
        like.append(float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b))))
    gap = np.abs(P0.exp().cpu().numpy() - np.array([c[2] for c in D]))
    say(
        f'信号 {np.mean(like):.2f}（按全军算时最多 0.39）；把握和游戏里差：中间 {np.median(gap):.4f}，最差百分之一 {np.quantile(gap, 0.99):.4f}'
    )
    assert np.median(gap) < 0.005 and np.quantile(gap, 0.99) < 0.08, '学习时算的概率和游戏里的对不上'
    op = torch.optim.Adam(net.parameters(), lr=lr, eps=1e-5)
    for ep in range(1, 9):
        kl, en, up = [], [], []
        for i in grand.batches(D, W, ids, 1024, r):
            j, l, v = look(i)
            p, d = l.exp(), l.gather(1, took[j, None])[:, 0] - P0[j]
            q, a = d.exp(), rest[j] - A0[j]
            e = -(p * l.clamp(min=-30)).sum(1).mean()
            loss = -(p * v).sum(1).mean() - torch.min(q * a, q.clamp(0.8, 1.2) * a).mean() - curious * e
            op.zero_grad()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(net.parameters(), 0.5)
            op.step()
            kl.append((q - 1 - d).detach().mean())
            en.append(e.detach())
            up.append((q * rest[j]).detach().mean())
            if len(kl) % 100 == 0 and DEV == 'mps':
                torch.mps.empty_cache()
        moved, mean = torch.stack(kl[-50:]).mean().item(), lambda v: torch.stack(v[-200:]).mean().item()
        say(f'第 {ep} 遍：改动 {moved:.3f}，犹豫 {mean(en):.2f}，小队战绩预计变好 {mean(up) - rest.mean().item():+.3f}')
        grand.store(net.cpu(), f'{out}/练{ep}.mind')
        net.to(DEV)
        if moved > far:
            break


def change(out, mind, new, n=40000, heat=0.3):
    """同一批局面，两版各会怎么选（按考试的随机度）。和起点不一样不是错，不能拿来拦她：好坏只看考试的输赢"""
    import torch
    from whose import DEV

    with open(sorted(glob.glob(out + '/局*.pkl'))[0], 'rb') as f:
        data = pickle.load(f)[::8]  # 每 8 局取 1 局，各张图都有
    D = [c for _, _, R, _ in data for q, _ in R for c in q]
    W = [w for _, _, R, _ in data for _, q in R for w in q]
    del data
    keep = np.random.default_rng(3).permutation(len(D))[:n]
    D, W = [D[k] for k in keep], [W[k] for k in keep]
    T, share, extra = general.TYPES, [], []
    for f in (mind, new):
        net = grand.build(96, 3, S=general.S, A=general.C).to(DEV)
        net.load_state_dict(torch.load(f + '.pt', map_location=DEV)['net'])
        sums, more = torch.zeros(T, device=DEV), torch.zeros(6, device=DEV)
        with torch.no_grad():
            for i in grand.batches(D, W, np.arange(len(D)), 2048):
                g, k, x, c, m, _ = general.tensors([D[q] for q in i], [W[q] for q in i], DEV)
                p = torch.softmax(net(g, k, x, c, m)[0] / heat, 1)
                sums += (p[..., None] * c[..., :T]).sum((0, 1))
                see = [T, T + 5, T + 7, T + 11, general.SAME]  # 打过去、多远、敌我对比、那里已有的友军、和原来一样
                more[:5] += (p[..., None] * c[..., see]).sum((0, 1))
                more[5] += p.max(1).values.sum()
        share.append(100 * (sums / sums.sum()).cpu().numpy())
        extra.append((more / len(D)).cpu().numpy())
    print(f'{len(D)} 个局面，随机度 {heat}\n去哪里        起点     新版     变化')
    for k in np.argsort(-share[0]):
        a, b = share[0][k], share[1][k]
        print(
            f'  {general.KINDS[k]:　<5} {a:6.1f}% {b:6.1f}%  {b - a:+6.1f}{"  ← 新花样" if abs(b - a) > 5 or b < a / 2 and a > 1 else ""}'
        )
    for k, w in enumerate(
        (
            '打过去（不是只走过去）',
            '平均走多远（千）',
            '那里敌人是自己几倍',
            '那里的友军（对数）',
            '不改主意',
            '最有把握的那个选择',
        )
    ):
        print(f'  {w}：{extra[0][k]:.2f} → {extra[1][k]:.2f}')


def main():
    p = argparse.ArgumentParser()
    p.add_argument('what', choices=['play', 'check', 'learn', 'change', 'exam'])
    p.add_argument('out')
    p.add_argument('--mind', default=general.B + '指挥-模仿.mind')
    p.add_argument('--games', type=int, default=2000)
    p.add_argument('--hold', type=int, default=8)
    p.add_argument('--jobs', type=int, default=4)
    p.add_argument('--part', type=float, default=0.5, help='check 时抽几成命令')
    p.add_argument('--new', help='change：新版')
    p.add_argument('--window', type=int, default=30, choices=WINDOWS, help='learn：看小队下令后多少秒')
    p.add_argument('--far', type=float, default=0.05, help='learn：改动超过这么多就停')
    p.add_argument('--seeds', type=int, default=23)
    p.add_argument('--first', type=int, default=96000, help='exam：第一颗种子')
    p.add_argument('--cloud', type=float, default=0)
    a = p.parse_args()
    general.HOLD = a.hold
    if a.cloud:
        cloud.SKIP += ['*.buys', '*.fields', '*.done.csv', '*deeds.csv']
        cloud.start(a.cloud)
    if a.what == 'play':
        play(a.out, a.games, a.mind, a.jobs)
    elif a.what == 'check':
        check(a.out, a.mind, a.part)
    elif a.what == 'change':
        change(a.out, a.mind, a.new)
    elif a.what == 'learn':
        learn(a.out, a.mind, a.window, a.far)
    else:
        for new in a.out.split(','):
            for foe, name in (('', '手写指挥'), (os.path.abspath(a.mind), '起点')):
                line = f'{new} 对{name}：' + general.test(new, a.seeds, a.jobs, a.first, '0.3', foe)
                print(line, flush=True)
                print(line, file=open(os.path.dirname(os.path.abspath(new)) + '/考试.txt', 'a'), flush=True)


if __name__ == '__main__':
    main()
