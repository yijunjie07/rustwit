#!/usr/bin/env python3
"""第 2 步“养”：海选选出来的性子各自练。走法的性子整局固定，所以不会变回去；练的是买兵的大脑，学这种走法该配什么兵。
只看输赢，不写打法。对手：一半是原来的她，四分之一是自己，四分之一是别的性子。
用法：RW_BUILD=…/build bench/foster.py 目录 --from 海选目录 --ids 340,374 --rounds 2 --games 2000 --cloud inf    断了用同一条命令接着练"""

import argparse, fcntl, gc, os, pickle, random, shutil, subprocess, sys, tempfile, time

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np

import arena, cloud, general, grand, records, referee, whims

A, PART = 41, (240, 600)  # 性子在第几秒换段
HEAT = 1.0  # 练习时买兵的随机度；考试 0.3
LEAD = general.B + '指挥-模仿.mind'
TEST = 130000  # 考试的种子，从没用过


def scaled(w, heat):
    """游戏里买兵的性子加在“分数 ÷ 随机度”之后，所以要跟着随机度缩放：以考试的 0.3 为准。
    第一次小试忘了这件事，练习时性子大了 3.3 倍，练的和考的不是同一个她，白练了 8000 局"""
    v = np.round(w, 2).astype(float)
    v[: 3 * A] *= 0.3 / heat
    return v


def play(j):
    """sides：每边 (买兵的大脑, 性子或 None)；learn：哪几边的选择要拿来学；都不学就是考试，只留成绩、造什么、怎么走"""
    m, seed, sides, heat, learn, *more = j
    plan = [q[2] if len(q) > 2 else '' for q in sides]  # 第三项（可以没有）：手写部分的数字，例如 wing=1200
    sides = [q[:2] for q in sides]
    a = argparse.Namespace(work=tempfile.mkdtemp(prefix='rwf-', dir='/tmp'), min=25, plan=plan[0], versus=plan[1])
    x = ['-Drwbrain.rows=true', '-Drwbrain.early=4', f'-Drwbrain.guess={general.GUESS}', '-Drwbrain.hold=8']
    if any(learn):
        x.append('-Drwbrain.fields=true')
    for t, (mind, w) in enumerate(sides):
        x += [f'-Drwbrain.mind.{t}=fixed', f'-Drwbrain.buy.{t}={mind}', f'-Drwbrain.heat.{t}={heat}']
        x += [f'-Drwbrain.micro.{t}={general.HANDS}', f'-Drwbrain.general.{t}={LEAD}', f'-Drwbrain.calm.{t}=0.3']
        if w is not None:
            v = [f'{q:.4f}' for q in scaled(w, heat)]
            x += [f'-Drwbrain.whim.{t}=' + ','.join(v[: 3 * A]), f'-Drwbrain.urge.{t}=' + ','.join(v[3 * A :])]
    x += more[0] if more else []
    a.extra = lambda _: x
    try:
        g = arena.play((m, seed, 0, 0, a))
        d = g['dir'] + '/log/team'
        X = [records.rows(f'{d}{t}.rows.csv') for t in (0, 1)]
        if not any(learn):
            return dict(
                error=g['error'],
                result=g.get('result'),
                rich=g['rich'] if 'rich' in g else arena.rich(g.get('stat', [])),
                me=[whims.style(q) for q in X],
                go=[whims.march(f'{d}{t}.orders') for t in (0, 1)],
                rows=X,
            )
        C, W = [[], []], [[], []]
        for t in (0, 1):
            if learn[t]:
                c = records.choices(f'{d}{t}.buys')
                W[t] = [q.copy() for q in grand.fields(f'{d}{t}.fields', len(c))]
                C[t] = [(*q[:3], q[3].copy(), q[4].copy()) for q in c[: len(W[t])]]
        g['who'], g['deeds'] = ['她' if q else '别人' for q in learn], [[], []]
        return g, X, C, W
    finally:
        shutil.rmtree(a.work, ignore_errors=True)


def learn(pkl, start, whim, out, seed, gate, lr=1e-4, curious=0.01, lam=0.7):
    """和买兵自练同一套办法；只多一件事：算概率时加上固定的性子"""
    import torch

    os.nice(8)
    dev = 'mps' if torch.backends.mps.is_available() else 'cpu'
    t0 = time.time()
    with open(pkl, 'rb') as f:
        D = pickle.load(f)
    data = [(g, X, [[(*c, w) for c, w in zip(C[t], W[t])] for t in (0, 1)], '') for g, X, C, W in D if not g['error']]
    ref = referee.judge(data)
    C, V, G, _ = referee.gains(data, ref, '她', lam)
    n_games = len(data)
    del D, data
    gc.collect()
    W = [c[5] for c in C]
    B = torch.from_numpy(np.round(scaled(np.load(whim), HEAT), 4)[: 3 * A].reshape(3, A).astype('f4')).to(dev)
    part = torch.from_numpy(np.searchsorted(PART, [c[0] for c in C], side='right')).to(dev)
    Z = np.clip((V - V.mean()) / (V.std() + 1e-6), -3, 3)
    Z = torch.from_numpy(((Z - Z.mean()) / Z.std()).astype('f4')).to(dev)
    took = torch.from_numpy(np.array([c[1] for c in C], 'i8')).to(dev)
    mind, ids, rr = grand.load(start, dev), np.arange(len(C)), np.random.default_rng(seed)

    def odds(i):
        g, k, x, c, m = grand.tensors([C[q] for q in i], [W[q] for q in i], dev)
        j = torch.from_numpy(i).to(dev)
        return torch.log_softmax(mind(g, k, x, c, m)[0] / HEAT + (c * B[part[j]][:, None]).sum(2), 1)

    P0 = torch.zeros(len(C), device=dev)
    with torch.no_grad():
        for i in grand.batches(C, W, ids, 1024):
            j = torch.from_numpy(i).to(dev)
            P0[j] = odds(i).gather(1, took[j, None])[:, 0]
    gap = np.abs(P0.exp().cpu().numpy() - np.array([c[2] for c in C]))
    print(
        f'  {n_games} 局，{len(C)} 次选择；概率核对：中间差 {np.median(gap):.4f}，最差的百分之一差 {np.quantile(gap, 0.99):.4f}'
    )
    if np.median(gap) > 0.005 or np.quantile(gap, 0.99) > 0.08:
        print('!! 停下：学习时算的概率和游戏里的对不上')
        sys.exit(3)

    def direction(p):
        mind.zero_grad()
        for i in grand.batches(C, W, p, 1024):
            j = torch.from_numpy(i).to(dev)
            (-(odds(i).gather(1, took[j, None])[:, 0] * Z[j]).sum()).backward()
        return torch.cat([p.grad.flatten() for p in mind.parameters() if p.grad is not None]).cpu().numpy()

    u = np.unique(G)
    fold = (rr.permutation(len(u)) % 16)[np.searchsorted(u, G)]
    way, cut = np.array([direction(ids[fold == k]) for k in range(16)]), []
    for _ in range(200):
        o = rr.permutation(16)
        a, b = way[o[:8]].sum(0), way[o[8:]].sum(0)
        cut.append(a @ b / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-9))
    same = float(np.mean(cut))
    if same < gate:
        print(f'!! 信号太弱：两半方向相似 {same:.2f}，要到 {gate}。停下，不硬练')
        sys.exit(2)
    mind.zero_grad()
    op = torch.optim.Adam(mind.parameters(), lr=lr, eps=1e-5)
    for ep in range(6):
        kl, en = [], []
        for i in grand.batches(C, W, ids, 1024, rr):
            j = torch.from_numpy(i).to(dev)
            l = odds(i)
            d = l.gather(1, took[j, None])[:, 0] - P0[j]
            q, e = d.exp(), -(l.exp() * l.clamp(min=-30)).sum(1).mean()
            loss = -torch.min(q * Z[j], q.clamp(0.8, 1.2) * Z[j]).mean() - curious * e
            op.zero_grad()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(mind.parameters(), 0.5)
            op.step()
            kl.append((d.detach().exp() - 1 - d.detach()).mean())
            en.append(e.detach())
            if len(kl) % 20 == 0 and torch.stack(kl[-20:]).mean().item() > 0.03:
                break
        far = torch.stack(kl[-20:]).mean().item()
        if far > 0.02:
            break
    grand.store(mind.cpu(), out)
    print(
        f'  学 {time.time() - t0:.0f} 秒：两半方向相似 {same:.2f}，过 {ep + 1} 遍，改动 {far:.3f}，犹豫 {torch.stack(en).mean().item():.2f}'
    )


def main():
    p = argparse.ArgumentParser()
    p.add_argument('out')
    p.add_argument('--from', dest='src')
    p.add_argument('--ids', default='340,374')
    p.add_argument('--rounds', type=int, default=2)
    p.add_argument('--games', type=int, default=2000)
    p.add_argument('--seeds', type=int, default=46, help='考试几颗种子；46 = 每场 828 局')
    p.add_argument('--gate', type=float, default=0.4)
    p.add_argument('--jobs', type=int, default=4)
    p.add_argument('--cloud', type=float, default=0)
    p.add_argument('--learn', nargs=5, help='内部用：对局 起点 性子 输出 种子')
    a = p.parse_args()
    if a.learn:
        return learn(*a.learn[:4], int(a.learn[4]), a.gate)
    a.out = os.path.abspath(a.out)
    os.makedirs(a.out, exist_ok=True)
    lock = open(a.out + '/锁', 'a')  # 同一个训练只许有一份：断线重连时，旧的那份可能还活着。程序一结束，锁自己就开
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        sys.exit('!! 这个训练已经有一份在跑了，不再开第二份')
    L = open(a.out + '/结果.txt', 'a')

    def say(*x):
        print(*x, file=L, flush=True)
        print(*x, flush=True)

    ids = [int(q) for q in a.ids.split(',')]
    allw = np.load(a.src + '/性子.npz')['W']
    whims.COLS = whims.COLS + [18, 21]
    mind = lambda w, r: f'{a.out}/{w}/脑{r}.mind'
    for w in ids:
        os.makedirs(f'{a.out}/{w}', exist_ok=True)
        np.save(f'{a.out}/{w}/性子.npy', allw[w])
        if not os.path.exists(mind(w, 0) + '.pt'):
            shutil.copy(general.BRAIN, mind(w, 0))
            shutil.copy(general.BRAIN + '.pt', mind(w, 0) + '.pt')
    skip = list(cloud.SKIP)
    if a.cloud:
        cloud.start(a.cloud)
    N, busy, dead = arena.names(), [], set()

    def settle():
        """等上一个学完；Mac 一次只学一个"""
        while busy:
            w, r, q = busy.pop()
            o = q.communicate()[0].strip()
            say(f'{w} 号第 {r} 轮\n{o}')
            if q.returncode:
                dead.add(w)
                say(f'!! {w} 号停下，退出码 {q.returncode}')
            else:
                os.remove(f'{a.out}/{w}/局{r}.pkl')

    def study(w, r):
        settle()
        c = [sys.executable, os.path.abspath(__file__), a.out, '--gate', str(a.gate if r == 1 else 0), '--learn']
        c += [f'{a.out}/{w}/局{r}.pkl', mind(w, r - 1), f'{a.out}/{w}/性子.npy', mind(w, r), str(r)]
        busy.append((w, r, subprocess.Popen(c, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)))

    def exam(w, r):
        f = f'{a.out}/{w}/考{r}.pkl'
        if os.path.exists(f):
            return
        cloud.SKIP[:] = [*skip, '*.buys', '*.fields', '*.grounds', '*.done.csv', '*deeds.csv']
        me, old = (mind(w, r), allw[w]), (general.BRAIN, None)
        J = [(m, TEST + s, [me, old] if t == 0 else [old, me], 0.3, (0, 0)) for s in range(a.seeds) for m in N for t in (0, 1)]
        t0, R = time.time(), general.many(J, a.jobs, play)
        good = [(k, q) for k, q in enumerate(R) if not q['error']]
        v = np.array([0.5 if q['result'] == 'draw' else float((q['result'] == 'win') == (k % 2 == 0)) for k, q in good])
        E = [
            dict(
                key=(w, J[k][0], J[k][1], k % 2),
                score=s,
                me=q['me'][k % 2],
                foe=q['me'][1 - k % 2],
                go=q['go'][k % 2],
                went=q['go'][1 - k % 2],
            )
            for (k, q), s in zip(good, v)
        ]
        z = whims.table(E, [w])[w][3]
        with open(f, 'wb') as o:
            pickle.dump(E, o)
        h = whims.halves(z)
        say(
            f'{w} 号考试（练 {r} 轮，对原来的她）：{(v == 1).sum()} 胜 {(v == 0).sum()} 负 {(v == 0.5).sum()} 平，得分 '
            f'{100 * v.mean():.1f}% ±{196 * v.std() / len(v) ** 0.5:.1f}；出错 {len(R) - len(good)}；{time.time() - t0:.0f} 秒；'
            f'造什么差 {h[0]:.2f}，怎么走差 {h[1]:.2f}；{whims.tell(z, 8)}'
        )

    for r in range(1, a.rounds + 1):
        for w in ids:
            if w in dead or os.path.exists(mind(w, r) + '.pt'):
                continue
            box = f'{a.out}/{w}/局{r}.pkl'
            if not os.path.exists(box):
                if not os.path.exists(mind(w, r - 1) + '.pt'):
                    settle()
                if w in dead:
                    continue
                cloud.SKIP[:] = [*skip, '*.orders', '*.grounds', '*.done.csv', '*deeds.csv']
                R, J = random.Random(1000 * r + w), []
                for k in range(a.games):
                    kind = R.choices('原自别', [0.5, 0.25, 0.25])[0]
                    o = R.choice([q for q in ids if q != w] or [w])
                    last = max(q for q in range(r) if os.path.exists(mind(o, q) + '.pt'))
                    me = (mind(w, r - 1), allw[w])
                    foe = {'原': (general.BRAIN, None), '自': me, '别': (mind(o, last), allw[o])}[kind]
                    t = k % 2
                    J.append(
                        (
                            N[k // 2 % len(N)],
                            200000 + 10000 * r + 1000 * (w % 10) + k // 2 // len(N),
                            [me, foe] if t == 0 else [foe, me],
                            HEAT,
                            (1, 1) if kind == '自' else (1 - t, t),
                        )
                    )
                t0, D = time.time(), general.many(J, a.jobs, play)
                old = [
                    0.5 if g.get('result') == 'draw' else float((g.get('result') == 'win') == (j[4] == (1, 0)))
                    for j, (g, *_) in zip(J, D)
                    if general.BRAIN in (j[2][0][0], j[2][1][0]) and not g['error']
                ]
                say(
                    f'{w} 号第 {r} 轮：{len(D)} 局 {time.time() - t0:.0f} 秒，出错 {sum(bool(q[0]["error"]) for q in D)}；练习时对原来的她 {100 * np.mean(old):.0f}%（{len(old)} 局）'
                )
                with open(box + '.tmp', 'wb') as o:
                    pickle.dump(D, o, protocol=5)
                os.replace(box + '.tmp', box)
                del D
                gc.collect()
            study(w, r)
        if r == 1:
            for w in ids:
                exam(w, 0)
        elif r % 2 == 0 and r < a.rounds:
            settle()
            for w in ids:
                if w not in dead:
                    exam(w, r)
    settle()
    for w in ids:
        if w not in dead and os.path.exists(mind(w, a.rounds) + '.pt'):
            exam(w, a.rounds)


if __name__ == '__main__':
    main()
