#!/usr/bin/env python3
"""第 2 步：指挥部队。先旁听手写指挥 Army.java，学到和它一样会带兵；以后再自己打、自己练。
bench/general.py collect 目录 局数 [--lead 指挥.mind]    存下每个小队该去哪；带 --lead 时由学生带兵、老师只在旁边说该怎么做
bench/general.py copy 目录[,目录…] 输出.mind [--eyes 大脑.mind] [--epochs 8]   模仿；--eyes 是借用看战场的那部分
bench/general.py test 指挥.mind [--seeds 23]    考试：两边一样的买兵和微操，一边她指挥，一边手写指挥；50% 就是一样强
bench/general.py learn 目录 起点.mind [--rounds 3 --games 1000] [--cloud 核时]    自己和自己打，只看输赢；--cloud 是送到超算上打，最多用这么多核时"""

import argparse, collections, glob, os, pickle, random, shutil, sys, tempfile, time, zlib
from concurrent.futures import ThreadPoolExecutor
import numpy as np

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import arena, cloud, crew, grand, records, referee

S, C, T = 28 + 26, 38, grand.T
B = arena.P + '/大脑/'
BRAIN, HANDS, GUESS = B + '新大脑-自练16轮.mind', B + '微操.net', B + '猜对手.guess'


def unzip(f):
    try:
        return zlib.decompressobj().decompress(open(f, 'rb').read())
    except (OSError, zlib.error):
        return b''


def orders(f):
    """[(秒, 选了第几个, 概率, 局势, 各选择)]，数值是百分之一"""
    b = unzip(f)
    z = np.frombuffer(b[: len(b) // 2 * 2], '>i2').astype(np.int16)
    r, i = [], 0
    while i + 4 <= len(z):
        n = int(z[i + 1])
        e = i + 4 + S + n * C
        if e > len(z):
            break
        r.append((int(z[i]), int(z[i + 2]), z[i + 3] / 30000, z[i + 4 : i + 4 + S], z[i + 4 + S : e].reshape(n, C)))
        i = e
    return r


HOLD = 3  # 小队下了命令坚持几秒再重新想


def read(d, mine):
    """一局的记录：双方家底、每次下令和当时的战场。mine：只留哪几边的令，压着放；None = 都留，原样放"""
    X, R = [records.rows(f'{d}/log/team{t}.rows.csv') for t in (0, 1)], []
    for t in (0, 1):
        if mine and not mine[t]:
            R.append(([], []))
            continue
        c = orders(f'{d}/log/team{t}.orders')
        w = grand.fields(f'{d}/log/team{t}.grounds', len(c))
        R.append(([(*q[:3], q[3].copy(), Tight(q[4])) for q in c], [Tight(q) for q in w]) if mine else (c, w))
    return X, R


def play(j, mine=None):
    """j：图、种子、每边 (买兵的大脑, 指挥, 随机度, 旋钮)、其他参数。指挥：'' 手写，'watch' 手写并记录，文件 = 她。
    随机度可以写成“买兵/指挥”；一边写成数字 = 原版 AI，数字是它的难度"""
    m, seed, sides, more = j
    me = 1 if isinstance(sides[0], int) else 0
    van = isinstance(sides[1 - me], int)
    level = sides[1 - me] if van else 0
    a = argparse.Namespace(
        work=tempfile.mkdtemp(prefix='rwn-', dir='/tmp'), min=25, plan=sides[me][3], versus=None if van else sides[1][3]
    )
    a.extra = lambda s: (
        [f'-Drwbrain.hold={HOLD}', '-Drwbrain.rows=true', f'-Drwbrain.guess={GUESS}']
        + [f'-Drwbrain.mind.{t}=fixed' for t in (0, 1)]
        + [
            q
            for t, side in enumerate(sides)
            if not isinstance(side, int)
            for brain, lead, heat, _ in [side]
            for q in [f'-Drwbrain.buy.{t}={brain}', f'-Drwbrain.heat.{t}={heat.split("/")[0]}', f'-Drwbrain.micro.{t}={HANDS}']
            + ([f'-Drwbrain.general.{t}={lead}', f'-Drwbrain.calm.{t}={heat.split("/")[-1]}'] if lead else [])
        ]
        + more
    )
    try:
        g = arena.play((m, seed, me, level, a))
        d = g['dir']
        o = open(d + '/out.txt', errors='replace').read()
        if g['error']:
            print('!! 出错', m, seed, o[max(0, o.find('BRAIN ERROR')) :][:600], flush=True)
        g['pace'] = [l for l in o.split('\n') if l.startswith('GENERAL')]
        g['rows'], R = read(d, mine)
        return g, R
    finally:
        shutil.rmtree(a.work, ignore_errors=True)


def collect(out, n, lead, jobs, first):
    """各种买法、各种随机度都要有，不然她只认得一种局面"""
    os.makedirs(out, exist_ok=True)
    N, r = arena.names(), random.Random(first)
    buy = [BRAIN] * 3 + [B + '买兵-第七期.buy', B + '新大脑-模仿.mind']
    J = [
        (
            N[k % len(N)],
            first + k,
            [(r.choice(buy), lead or 'watch', r.choice(['0.3', '1']), '') for _ in (0, 1)],
            ['-Drwbrain.teach=true'],
        )
        for k in range(n)
    ]
    t, rows, bad = time.time(), 0, 0
    with ThreadPoolExecutor(64 if crew.ON else jobs) as ex:
        for k in range(0, n, 40):
            G = list(ex.map(play, J[k : k + 40]))
            with open(f'{out}/{first + k}.pkl.tmp', 'wb') as f:
                pickle.dump([(g.get('result'), R) for g, R in G], f)
            os.replace(f'{out}/{first + k}.pkl.tmp', f'{out}/{first + k}.pkl')
            rows += sum(len(w) for _, R in G for _, w in R)
            bad += sum(bool(g['error']) for g, _ in G)
            print(f'{k + len(G)} 局，{rows} 次，{time.time() - t:.0f} 秒，出错 {bad}；{G[0][0]["pace"]}', flush=True)


class Tight:
    """压着放的一张表，用的时候才打开：1000 局原样放要 5 GB 内存"""

    __slots__ = ('b', 'shape', 'kind')

    def __init__(s, a):
        s.b, s.shape, s.kind = zlib.compress(a.tobytes(), 1), a.shape, a.dtype.str

    def __len__(s):
        return s.shape[0]

    def open(s):
        return np.frombuffer(zlib.decompress(s.b), s.kind).reshape(s.shape)


def tensors(ch, W, dev):
    import torch

    loose = lambda a: a.open() if isinstance(a, Tight) else a

    g = np.zeros((len(W), max(1, max(len(w) for w in W)), T), np.float32)
    m = np.array([len(c[4]) for c in ch])
    c = np.zeros((len(ch), m.max(), C), np.float32)
    for k, w in enumerate(W):
        g[k, : len(w)] = loose(w)
        c[k, : m[k]] = loose(ch[k][4])
    f = lambda a: torch.from_numpy(a).to(dev)
    return (
        f(g / 32),
        f(np.array([len(w) for w in W])),
        f(np.array([q[3] for q in ch], np.float32) / 100),
        f(c / 100),
        f(m),
        f(np.array([q[1] for q in ch])),
    )


TYPES = 11
KINDS = '回家 我的矿 空矿 敌矿 敌老家 敌建筑 敌工厂 敌工人 敌军 会合 不动'.split()


def copy(dirs, out, eyes, epochs, lr=1e-3, size=256):
    import torch

    dev = 'mps' if torch.backends.mps.is_available() else 'cpu'
    D, W, game = [], [], []
    n = 0
    for f in sorted(q for d in dirs.split(',') for q in glob.glob(d + '/*.pkl')):
        for _, R in pickle.load(open(f, 'rb')):
            n += 1
            for c, w in R:
                D += c[: len(w)]
                W += w
                game += [n] * len(w)
    game = np.array(game)
    r = np.random.default_rng(1)
    val = np.isin(game, r.choice(np.arange(1, n + 1), max(1, n // 10), replace=False))
    tr, va = np.where(~val)[0], np.where(val)[0]
    va = r.permutation(va)[:12000]
    torch.manual_seed(1)
    net = grand.build(96, 3, S=S, A=C).to(dev)
    if eyes:
        old = torch.load(eyes + '.pt', map_location=dev)['net']
        mine = net.state_dict()
        take = {k: v for k, v in old.items() if k in mine and v.shape == mine[k].shape and not k.startswith('worth')}
        net.load_state_dict({**mine, **take})
        print(f'借用了 {len(take)} 组看战场的权重')
    op = torch.optim.AdamW(net.parameters(), lr=lr, weight_decay=1e-3)
    size_of = np.array([len(q[4]) for q in D])
    total = epochs * (len(tr) // size + 20)
    sch = torch.optim.lr_scheduler.OneCycleLR(op, lr, total_steps=total, pct_start=0.1)
    print(f'{n} 局，{len(D)} 次，平均 {size_of.mean():.0f} 个选择；参数 {sum(p.numel() for p in net.parameters())}', flush=True)

    def run(i):
        g, k, x, c, m, y = tensors([D[q] for q in i], [W[q] for q in i], dev)
        return torch.log_softmax(net(g, k, x, c, m)[0], 1), y

    for ep in range(epochs):
        t = time.time()
        net.train()
        blocks = [
            b[np.argsort(size_of[b], kind='stable')] for b in np.array_split(r.permutation(tr), max(1, len(tr) // (size * 16)))
        ]
        bs = [q for b in blocks for q in np.array_split(b, max(1, len(b) // size))]
        for k in r.permutation(len(bs)):
            l, y = run(bs[k])
            loss = -l.gather(1, y[:, None]).mean()
            op.zero_grad()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(net.parameters(), 1.0)
            op.step()
            if sch.last_epoch < total - 1:
                sch.step()
        net.eval()
        ls, hit, by, turn = [], [], collections.defaultdict(list), []
        with torch.no_grad():
            for q in np.array_split(va, max(1, len(va) // 512)):
                l, y = run(q)
                ls += (-l.gather(1, y[:, None])[:, 0]).tolist()
                h = (l.argmax(1) == y).tolist()
                hit += h
                for i, ok in zip(q, h):
                    row = D[i][4][D[i][1]]
                    by[KINDS[int(row[:11].argmax())] + ('' if row[11] else '（走）')].append(ok)
                    if not row[SAME]:
                        turn.append(ok)
        print(
            f'  第 {ep + 1} 遍 {time.time() - t:.0f} 秒：差距 {np.mean(ls):.3f}，和老师一样 {100 * np.mean(hit):.1f}%，老师改主意时一样 {100 * np.mean(turn):.1f}%（{len(turn)} 次）',
            flush=True,
        )
    print('  ' + '，'.join(f'{k} {100 * np.mean(v):.0f}%（{len(v)}）' for k, v in sorted(by.items(), key=lambda q: -len(q[1]))))
    grand.store(net, out)


SAME = 11 + 1 + 4 + 13  # “正在做的就是这件事”那一格


HEAT = 1.0  # 练习时指挥的随机度：要多试才学得到；考试用 0.3


def many(J, jobs, play=play):
    def one(j):
        with cloud.GATE:
            return play(j)

    cloud.MANY[0] = len(J)
    with ThreadPoolExecutor(len(J) if cloud.ALL else 64 if crew.ON else jobs) as ex:
        return list(ex.map(one if cloud.ALL else play, J))


def gains(data, ref, lam):
    """每次下令之后局面变好多少（裁判每 30 秒看一次双方家底）：近的多算、远的少算，最后接上真实胜负"""
    D, W, V, G = [], [], [], []
    for n, ts, both, e in referee.games_of(data):
        for t in (0, 1):
            ch, field = data[n][2][t]
            if not ch:
                continue
            v = np.r_[1 / (1 + np.exp(-ref.go(referee.books(both[t], both[1 - t]).astype(np.float32)))), e[t]]
            d = np.diff(v)
            a = np.zeros((len(lam), len(d) + 1))
            for k in reversed(range(len(d))):
                a[:, k] = d[k] + np.array(lam) * a[:, k + 1]
            s = np.array([c[0] for c in ch])
            D += ch
            W += field
            V.append(np.stack([np.interp(s, ts, q[:-1]) for q in a]))
            G += [n] * len(ch)
    A = np.concatenate(V, 1)
    A = np.clip((A - A.mean(1, keepdims=True)) / (A.std(1, keepdims=True) + 1e-6), -3, 3)
    return D, W, ((A - A.mean(1, keepdims=True)) / A.std(1, keepdims=True)).astype('f4'), np.array(G)


def learn(out, start, rounds, n, lr, curious, jobs, gate, seeds):
    """自己和自己打，只看输赢；对手只有现在的自己、旧版的自己和原版 AI。买兵、微操都固定不变，只练指挥"""
    import torch

    dev = 'mps' if torch.backends.mps.is_available() else 'cpu'
    out = os.path.abspath(out)
    os.makedirs(out, exist_ok=True)
    L = open(out + '/过程.txt', 'a')

    def say(*x):
        print(*x, file=L, flush=True)
        cloud.TALK(*x)

    referee.say = cloud.say = say
    free = torch.mps.empty_cache if dev == 'mps' else lambda: None  # 显卡用过的内存要自己还
    raw = lambda r: f'{out}/指挥{r:03d}.mind'
    if not os.path.exists(raw(0)):
        for e in ('.pt', ''):
            shutil.copy(start + e, raw(0) + e)
    at = max(int(f[-8:-5]) for f in glob.glob(out + '/指挥[0-9][0-9][0-9].mind'))
    keep = out + '/衰减.txt'
    past = []

    def net(f):
        m = grand.build(96, 3, S=S, A=C).to(dev)
        m.load_state_dict(torch.load(f + '.pt', map_location=dev)['net'])
        return m

    for r in range(at + 1, rounds + 1):
        t0, cur, box = time.time(), raw(r - 1), f'{out}/局{r:03d}.pkl'
        if os.path.exists(box):
            data = pickle.load(open(box, 'rb'))
        else:
            data = []
        if len(data) < n:
            R, N, J = random.Random(5000 + r), arena.names(), []
            her = lambda f: (BRAIN, f, f'0.3/{HEAT}', '')
            for k in range(n):
                kind = R.choices('自旧原', [0.5, 0.3, 0.2])[0]
                foe = {
                    '自': her(cur),
                    '旧': her(R.choice([raw(q) for q in range(max(0, r - 12), r)])),
                    '原': R.choice([1, 2, 2]),
                }[kind]
                J.append(
                    (
                        N[k % len(N)],
                        500000 + 1000 * r + k // len(N),
                        [foe, her(cur)] if k % 2 else [her(cur), foe],
                        ['-Drwbrain.early=4'],
                    )
                )

            def lean(j):
                """只留她自己下的令，压着放"""
                g, Q = play(j, [not isinstance(w, int) and w[1] == cur for w in j[2]])
                g['who'] = [w if isinstance(w, int) else os.path.basename(w[1]) for w in j[2]]
                return g, g.pop('rows'), Q, ''

            data += [q for q in many(J[len(data) :], jobs, lean) if not q[0]['error']]  # 以前打过的留着，只补不够的
            pickle.dump(data, open(box + '.tmp', 'wb'))
            os.replace(box + '.tmp', box)
        t1 = time.time()
        past = past[-1500:] + [(g, X, [[], []], '') for g, X, _, _ in data]
        ref = referee.judge(past)
        lams = (
            [float(open(keep).read())] if os.path.exists(keep) else [0.3, 0.6]
        )  # 0.3 = 主要看接下来一分钟；1000 局时它的信号 0.34，看 0.5 只有 0.26，看 0.9 只有 0.04
        D, W, A, G = gains(data, ref, lams)
        took = torch.from_numpy(np.array([c[1] for c in D], 'i8')).to(dev)
        mind, ids, rr = net(cur), np.arange(len(D)), np.random.default_rng(r)

        def odds(i):
            g, k, x, c, m, _ = tensors([D[q] for q in i], [W[q] for q in i], dev)
            return torch.log_softmax(mind(g, k, x, c, m)[0] / HEAT, 1)

        # 按局分成 16 份，算每份觉得该往哪改；随机对半分 200 次，看两半想法像不像
        P0, way = torch.zeros(len(D), device=dev), []
        u = np.unique(G)
        fold = (rr.permutation(len(u)) % 16)[np.searchsorted(u, G)]
        AT = torch.from_numpy(A).to(dev)
        for k in range(16):
            sums = [None] * len(lams)
            for i in grand.batches(D, W, ids[fold == k], 1024):
                j = torch.from_numpy(i).to(dev)
                lp = odds(i).gather(1, took[j, None])[:, 0]
                P0[j] = lp.detach()
                for q in range(len(lams)):
                    z = torch.autograd.grad(
                        -(lp * AT[q, j]).sum(),
                        [p for m, p in mind.named_parameters() if not m.startswith('worth')],
                        retain_graph=q + 1 < len(lams),
                    )
                    z = torch.cat([y.flatten() for y in z])
                    sums[q] = z if sums[q] is None else sums[q] + z
            way.append(torch.stack(sums).cpu().numpy())
            free()
        way, like = np.array(way), []
        for q in range(len(lams)):
            z = []
            for _ in range(200):
                o = rr.permutation(16)
                a, b = way[o[:8], q].sum(0), way[o[8:], q].sum(0)
                z.append(a @ b / (np.linalg.norm(a) * np.linalg.norm(b)))
            like.append(float(np.mean(z)))
        gap = np.abs(P0.exp().cpu().numpy() - np.array([c[2] for c in D]))
        if np.median(gap) > 0.005 or np.quantile(gap, 0.99) > 0.08:
            say(
                f'!! 停下：学习时算的概率和游戏里的对不上（中间 {np.median(gap):.4f}，最差的百分之一 {np.quantile(gap, 0.99):.4f}）'
            )
            sys.exit(3)
        best = int(np.argmax(like))
        if r == 1:
            say('  看多远：' + '，'.join(f'{l} 相似 {v:.2f}' for l, v in zip(lams, like)))
            if like[best] < gate:
                say(f'!! 信号太弱（要到 {gate}），停下，不白练')
                sys.exit(2)
            open(keep, 'w').write(str(lams[best]))
        A = AT[best]
        op = torch.optim.Adam(mind.parameters(), lr=lr, eps=1e-5)
        for ep in range(6):
            kl, en = [], []
            for i in grand.batches(D, W, ids, 1024, rr):
                j = torch.from_numpy(i).to(dev)
                l = odds(i)
                d = l.gather(1, took[j, None])[:, 0] - P0[j]
                q = d.exp()
                e = -(l.exp() * l.clamp(min=-30)).sum(1).mean()
                loss = -torch.min(q * A[j], q.clamp(0.8, 1.2) * A[j]).mean() - curious * e
                op.zero_grad()
                loss.backward()
                torch.nn.utils.clip_grad_norm_(mind.parameters(), 0.5)
                op.step()
                kl.append((q - 1 - d).detach().mean())
                en.append(e.detach())
                if len(kl) % 100 == 0:
                    free()
                if len(kl) % 20 == 0 and torch.stack(kl[-20:]).mean().item() > 0.03:
                    break
            far = torch.stack(kl[-20:]).mean().item()
            if far > 0.02:
                break
        won = collections.Counter()
        for g, *_ in data:
            foe = [w for w in g['who'] if w != os.path.basename(cur)]
            if foe:
                hers = g['who'].index(os.path.basename(cur))
                won[
                    '原版' if isinstance(foe[0], int) else '旧版',
                    1 if (g['result'] == 'win') == (g['side'] == hers) and g['result'] != 'draw' else 0,
                ] += 1
        say(
            f'第 {r} 轮 {len(data)}/{n} 局 {t1 - t0:.0f} 秒，学 {time.time() - t1:.0f} 秒；{len(D)} 次下令，相似 {like[best]:.2f}，过 {ep + 1} 遍，改动 {far:.3f}，犹豫 {torch.stack(en).mean().item():.2f}；'
            + ' '.join(f'对{k} {won[k, 1]}/{won[k, 1] + won[k, 0]}' for k in ('原版', '旧版') if won[k, 1] + won[k, 0])
        )
        grand.store(mind.cpu(), raw(r))
        os.remove(box)
        L.close()
        os.execv(sys.executable, [sys.executable, '-u', *sys.argv])  # 每轮学完重启自己：不然第 1 轮以后一直占着 14 GB
    if seeds:
        say('对手写指挥：' + test(raw(rounds), seeds, jobs, 93000, '0.3'))
        say('对起点：' + test(raw(rounds), seeds, jobs, 94000, '0.3', raw(0)))


def test(lead, seeds, jobs, first, heat, foe=''):
    N = arena.names()
    lead = os.path.abspath(lead) if lead not in ('random', 'watch') else lead
    J = []
    for s in range(first, first + seeds):
        for m in N:
            for side in (0, 1):
                w = [(BRAIN, lead, heat, ''), (BRAIN, foe, heat, '')]
                J.append((m, s, w[::-1] if side else w, []))
    t = time.time()
    G = [g for g, _ in many(J, jobs)]
    v = [0.5 if g.get('result') not in ('win', 'loss') else float((g['result'] == 'win') != bool(k % 2)) for k, g in enumerate(G)]
    line = f'{len(G)} 局 {time.time() - t:.0f} 秒：她指挥 {v.count(1.0)} 胜 {v.count(0.0)} 负 {v.count(0.5)} 平，得分 {100 * np.mean(v):.0f}% ±{196 * np.std(v) / len(v) ** 0.5:.0f}；出错 {sum(bool(g["error"]) for g in G)}；{G[0]["pace"]}'
    cloud.TALK(line)
    for i, m in enumerate(N):
        q = [x for k, x in enumerate(v) if k // 2 % len(N) == i]
        cloud.TALK(f'   {m[4:26]:<23} {100 * np.mean(q):.0f}%')
    return line


def main():
    p = argparse.ArgumentParser()
    p.add_argument('what', choices=['collect', 'copy', 'test', 'learn'])
    p.add_argument('a')
    p.add_argument('b', nargs='?')
    p.add_argument('--lead', default='')
    p.add_argument('--eyes', default='')
    p.add_argument('--epochs', type=int, default=8)
    p.add_argument('--seeds', type=int, default=23)
    p.add_argument('--first', type=int, default=0)
    p.add_argument('--heat', default='0.3')
    p.add_argument('--jobs', type=int, default=4)
    p.add_argument('--crew', action='store_true', help='让帮手一起打')
    p.add_argument('--cloud', type=float, default=0, help='送到超算上打，最多用这么多核时')
    p.add_argument('--rounds', type=int, default=3)
    p.add_argument('--games', type=int, default=2000)
    p.add_argument('--lr', type=float, default=1e-4)
    p.add_argument('--curious', type=float, default=0.01)
    p.add_argument('--gate', type=float, default=0.3, help='第 1 轮两半对局的想法至少要这么像，不然停下')
    p.add_argument('--hold', type=int, default=HOLD, help='小队下了命令坚持几秒再重新想')
    a = p.parse_args()
    globals()['HOLD'] = a.hold
    if a.crew:
        crew.start(a.jobs)
    if a.cloud:
        cloud.SKIP += ['*.buys', '*.fields', '*.done.csv', '*deeds.csv']
        cloud.start(a.cloud)
    if a.what == 'collect':
        collect(a.a, int(a.b), os.path.abspath(a.lead) if a.lead else '', a.jobs, a.first or 300000)
    elif a.what == 'copy':
        copy(a.a, a.b, a.eyes, a.epochs)
    elif a.what == 'learn':
        learn(a.a, a.b, a.rounds, a.games, a.lr, a.curious, a.jobs, a.gate, a.seeds)
    else:
        test(a.a, a.seeds, a.jobs, a.first or 92000, a.heat)


if __name__ == '__main__':
    main()
