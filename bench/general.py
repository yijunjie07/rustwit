#!/usr/bin/env python3
"""第 2 步：指挥部队。先旁听手写指挥 Army.java，学到和它一样会带兵；以后再自己打、自己练。
bench/general.py collect 目录 局数 [--lead 指挥.mind]    存下每个小队该去哪；带 --lead 时由学生带兵、老师只在旁边说该怎么做
bench/general.py copy 目录[,目录…] 输出.mind [--eyes 大脑.mind] [--epochs 8]   模仿；--eyes 是借用看战场的那部分
bench/general.py test 指挥.mind [--seeds 23]    考试：两边一样的买兵和微操，一边她指挥，一边手写指挥；50% 就是一样强"""

import argparse, collections, glob, os, pickle, random, shutil, sys, tempfile, time, zlib
from concurrent.futures import ThreadPoolExecutor
import numpy as np

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import arena, crew, grand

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


def play(j):
    """j：图、种子、每边 (买兵的大脑, 指挥, 随机度, 旋钮)、其他参数。指挥：'' 手写，'watch' 手写并记录，文件 = 她"""
    m, seed, sides, more = j
    a = argparse.Namespace(work=tempfile.mkdtemp(prefix='rwn-', dir='/tmp'), min=25, plan=sides[0][3], versus=sides[1][3])
    a.extra = lambda s: (
        ['-Drwbrain.rows=true', f'-Drwbrain.guess={GUESS}']
        + [f'-Drwbrain.mind.{t}=fixed' for t in (0, 1)]
        + [
            q
            for t, (brain, lead, heat, _) in enumerate(sides)
            for q in [f'-Drwbrain.buy.{t}={brain}', f'-Drwbrain.heat.{t}={heat}', f'-Drwbrain.micro.{t}={HANDS}']
            + ([f'-Drwbrain.general.{t}={lead}', f'-Drwbrain.calm.{t}={heat}'] if lead else [])
        ]
        + more
    )
    try:
        g = arena.play((m, seed, 0, 0, a))
        d = g['dir']
        o = open(d + '/out.txt', errors='replace').read()
        if g['error']:
            print('!! 出错', m, seed, o[max(0, o.find('BRAIN ERROR')) :][:600], flush=True)
        g['pace'] = [l for l in o.split('\n') if l.startswith('GENERAL')]
        R = []
        for t in (0, 1):
            c = orders(f'{d}/log/team{t}.orders')
            R.append((c, grand.fields(f'{d}/log/team{t}.grounds', len(c))))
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


def tensors(ch, W, dev):
    import torch

    g = np.zeros((len(W), max(1, max(len(w) for w in W)), T), np.float32)
    m = np.array([len(c[4]) for c in ch])
    c = np.zeros((len(ch), m.max(), C), np.float32)
    for k, w in enumerate(W):
        g[k, : len(w)] = w
        c[k, : m[k]] = ch[k][4]
    f = lambda a: torch.from_numpy(a).to(dev)
    return (
        f(g / 32),
        f(np.array([len(w) for w in W])),
        f(np.array([q[3] for q in ch], np.float32) / 100),
        f(c / 100),
        f(m),
        f(np.array([q[1] for q in ch])),
    )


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
    net = grand.build(64, 2, S=S, A=C).to(dev)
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


def test(lead, seeds, jobs, first, heat):
    N = arena.names()
    lead = os.path.abspath(lead) if lead not in ('random', 'watch') else lead
    J = []
    for s in range(first, first + seeds):
        for m in N:
            for side in (0, 1):
                w = [(BRAIN, lead, heat, ''), (BRAIN, '', heat, '')]
                J.append((m, s, w[::-1] if side else w, []))
    t = time.time()
    with ThreadPoolExecutor(64 if crew.ON else jobs) as ex:
        G = [g for g, _ in ex.map(play, J)]
    v = [0.5 if g.get('result') not in ('win', 'loss') else float((g['result'] == 'win') != bool(k % 2)) for k, g in enumerate(G)]
    print(
        f'{len(G)} 局 {time.time() - t:.0f} 秒：她指挥 {v.count(1.0)} 胜 {v.count(0.0)} 负 {v.count(0.5)} 平，得分 {100 * np.mean(v):.0f}% ±{196 * np.std(v) / len(v) ** 0.5:.0f}；出错 {sum(bool(g["error"]) for g in G)}；{G[0]["pace"]}'
    )
    for i, m in enumerate(N):
        q = [x for k, x in enumerate(v) if k // 2 % len(N) == i]
        print(f'   {m[4:26]:<23} {100 * np.mean(q):.0f}%')


def main():
    p = argparse.ArgumentParser()
    p.add_argument('what', choices=['collect', 'copy', 'test'])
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
    a = p.parse_args()
    if a.crew:
        crew.start(a.jobs)
    if a.what == 'collect':
        collect(a.a, int(a.b), os.path.abspath(a.lead) if a.lead else '', a.jobs, a.first or 300000)
    elif a.what == 'copy':
        copy(a.a, a.b, a.eyes, a.epochs)
    else:
        test(a.a, a.seeds, a.jobs, a.first or 92000, a.heat)


if __name__ == '__main__':
    main()
