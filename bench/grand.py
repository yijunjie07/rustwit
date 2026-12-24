#!/usr/bin/env python3
"""新大脑（小型 Transformer）：直接看战场上每一群单位。
bench/grand.py collect 大脑.buy 对手.guess 输出目录 局数        打对局，存下战场、选择和老师的把握
bench/grand.py copy 数据目录 老师.pkl 输出.mind [--d 64 --layers 2] [--epochs 12]   先学到和老师一样会买
bench/grand.py learn 目录 起点.mind 第七期.buy 对手.guess 小脑.net [--rounds 4 --games 2000 --lam .7]   自己打，自己练（只看输赢）；断了用同一条命令接着练"""

import argparse, os, pickle, random, struct, sys, tempfile, time, zlib, glob, shutil
from concurrent.futures import ThreadPoolExecutor
import numpy as np

P = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, P + '/bench')
sys.dont_write_bytecode = True
T, MOST, S, A = 30, 96, 44, 41


def build(d=64, layers=2, heads=4):
    import torch, torch.nn as nn, torch.nn.functional as F

    class Attend(nn.Module):
        def __init__(s):
            super().__init__()
            s.q, s.k, s.v, s.o = (nn.Linear(d, d) for _ in range(4))

        def forward(s, a, b, has):
            B, n, _ = a.shape
            m = b.shape[1]
            h = lambda x, k: x.view(B, k, heads, d // heads).transpose(1, 2)
            return s.o(
                F.scaled_dot_product_attention(h(s.q(a), n), h(s.k(b), m), h(s.v(b), m), attn_mask=has[:, None, None, :])
                .transpose(1, 2)
                .reshape(B, n, d)
            )

    class Mind(nn.Module):
        def __init__(s):
            super().__init__()
            s.shape = (d, layers, heads)
            s.all = nn.Linear(S, d)
            s.group = nn.Linear(T, d)
            s.at = nn.ModuleList([Attend() for _ in range(layers)])
            s.n1, s.n2 = (nn.ModuleList([nn.LayerNorm(d) for _ in range(layers)]) for _ in range(2))
            s.up = nn.ModuleList([nn.Linear(d, 2 * d) for _ in range(layers)])
            s.down = nn.ModuleList([nn.Linear(2 * d, d) for _ in range(layers)])
            s.last, s.n3 = nn.LayerNorm(d), nn.LayerNorm(d)
            s.choice, s.choice2 = nn.Linear(A, d), nn.Linear(d, d)
            s.cross = Attend()
            s.say1, s.say2 = nn.Linear(2 * d, d), nn.Linear(d, 1)
            s.worth = nn.Sequential(nn.Linear(d, d), nn.ReLU(), nn.Linear(d, 1))  # worth 只在训练时用

        def field(s, g, n, x):
            has = torch.arange(g.shape[1] + 1, device=g.device)[None] <= n[:, None]
            z = torch.cat([s.all(x)[:, None], s.group(g)], 1)
            for l in range(layers):
                q = s.n1[l](z)
                z = z + s.at[l](q, q, has)
                z = z + s.down[l](F.relu(s.up[l](s.n2[l](z))))
            return s.last(z), has

        def forward(s, g, n, x, c, m):
            z, has = s.field(g, n, x)
            o = s.choice2(F.relu(s.choice(c)))
            o = o + s.cross(s.n3(o), z, has)
            l = s.say2(F.relu(s.say1(torch.cat([o, z[:, :1].expand(-1, o.shape[1], -1)], 2))))[:, :, 0]
            return l.masked_fill(torch.arange(c.shape[1], device=c.device)[None] >= m[:, None], -1e9), s.worth(z[:, 0])[:, 0]

        def save(s, f):
            out = []

            def put(name, v):
                out.append(struct.pack('>H', len(name)) + name.encode() + struct.pack('>i', v.size) + v.astype('>f4').tobytes())

            for name, q in s.named_modules():
                if name.startswith('worth') or not isinstance(q, (nn.Linear, nn.LayerNorm)):
                    continue
                name = {
                    'at': lambda p: f'at.{p[1]}.{p[2]}',
                    'n1': '.'.join,
                    'n2': '.'.join,
                    'up': '.'.join,
                    'down': '.'.join,
                }.get(name.split('.')[0], '.'.join)(name.split('.'))
                w = q.weight.detach().cpu().numpy()
                put(name + '.w', w.T if w.ndim == 2 else w)
                put(name + '.b', q.bias.detach().cpu().numpy())
            with open(f + '.tmp', 'wb') as o:
                o.write(struct.pack('>iiiii', 0x4D494432, d, layers, heads, len(out)) + b''.join(out))
            os.replace(f + '.tmp', f)

    return Mind()


def fields(f, n):
    """每次选择时的战场：[群数×T 个字节]"""
    try:
        b = zlib.decompressobj().decompress(open(f, 'rb').read())
    except OSError:
        return []
    except zlib.error as e:
        print('!! 战场记录坏了，这局不学', f, e, flush=True)
        return []
    r, i = [], 0
    while i < len(b) and len(r) < n:
        k = b[i]
        e = i + 1 + k * T
        if e > len(b):
            break
        r.append(np.frombuffer(b, np.int8, k * T, i + 1).reshape(k, T))
        i = e
    return r


def parts(w):
    """'大脑.mind@偏好#习惯~0.3' → 文件、偏好、习惯、随机度"""
    w, _, h = w.partition('~')
    w, _, p = w.partition('#')
    f, _, mn = w.partition('@')
    return f, mn, p, h


def play(j):
    """who：两边的大脑文件，可带 @偏好；'' 是原版。返回两边的 (选择, 战场)，和 school 的裁判数据"""
    import arena, school

    m, seed, side, who, level, guess, more = j
    van = '' in who
    a = argparse.Namespace(work=tempfile.mkdtemp(prefix='rwg-', dir='/tmp'), min=25, plan='', versus=None if van else '')
    a.extra = lambda s: (
        ['-Drwbrain.rows=true', '-Drwbrain.fields=true', f'-Drwbrain.guess={guess}', '-Drwbrain.early=4']
        + [f'-Drwbrain.mind.{t}=fixed' for t in (0, 1)]
        + [
            q
            for t in (0, 1)
            if who[t]
            for f, mn, p, h in [parts(who[t])]
            for q in [f'-Drwbrain.buy.{t}={f}']
            + ([f'-Drwbrain.mania.{t}={mn}'] if mn else [])
            + ([f'-Drwbrain.plan.{t}={p}'] if p else [])
            + ([f'-Drwbrain.heat.{t}={h}'] if h else [])
        ]
        + more
    )
    g = arena.play((m, seed, side, level, a))
    d = g['dir']
    o = open(d + '/out.txt', errors='replace').read()
    X = [school.rows(f'{d}/log/team{t}.rows.csv') for t in (0, 1)]
    C = [school.choices(f'{d}/log/team{t}.buys') for t in (0, 1)]
    W = [fields(f'{d}/log/team{t}.fields', len(C[t])) for t in (0, 1)]
    g['deeds'] = school.deeds(d + '/log', C)
    g['pace'] = [l for l in o.split('\n') if l.startswith('MIND')]
    if g['error']:
        print('!! 出错', m, seed, o[max(0, o.find('BRAIN ERROR')) :][:400], flush=True)
    shutil.rmtree(a.work, ignore_errors=True)
    g['who'] = who
    return g, X, C, W


def names():
    import arena

    return [
        m
        for m in sorted(os.listdir(arena.MAPS))
        if m.startswith('[p2]')
        and m.endswith('.tmx')
        and any(q in m for q in 'Beach,Big Is,Dire,Fire,Hills,Ice,Lake,Small,Two'.split(','))
    ]


def collect(brain, guess, out, n):
    import school

    os.makedirs(out, exist_ok=True)
    R = random.Random(5)
    N = names()
    brain, guess = os.path.abspath(brain), os.path.abspath(guess)
    J = []
    for k in range(n):
        side = k % 2
        foe = R.choice(
            ['', brain, brain + '@' + R.choice(school.MANIA), brain + '@' + R.choice(school.MANIA), brain + '@' + school.turn()]
        )
        me = brain + ('@' + R.choice(school.MANIA + ['aa', 'eco']) + ':0:9999:1.5' if R.random() < 0.35 else '')
        J.append(
            (
                N[k % len(N)],
                50000 + k,
                side,
                [me, foe] if side == 0 else [foe, me],
                R.choice([1, 2]) if foe == '' else 0,
                guess,
                [],
            )
        )
    t = time.time()
    done = 0
    with ThreadPoolExecutor(int(os.environ.get('JOBS', 5))) as ex:
        for k in range(0, n, 40):
            r = list(ex.map(play, J[k : k + 40]))
            pickle.dump(
                [
                    (
                        dict(who=g['who'], result=g.get('result')),
                        [[(c[0], c[1], c[2], c[3], c[4]) for c in C[t][: len(W[t])]] for t in (0, 1)],
                        W,
                    )
                    for g, X, C, W in r
                ],
                open(f'{out}/{k:05d}.pkl', 'wb'),
            )
            done += sum(len(w) for _, _, _, W in r for w in W)
            print(
                f"{k + len(r)} 局，{done} 次选择，{time.time() - t:.0f} 秒，出错 {sum(bool(g['error']) for g, *_ in r)}",
                flush=True,
            )


def tensors(ch, W, dev):
    """一批选择题，补齐成一样长"""
    import torch

    g = np.zeros((len(W), max(1, max(len(w) for w in W)), T), np.float32)
    n = np.array([len(w) for w in W])
    m = np.array([len(c[4]) for c in ch])
    c = np.zeros((len(ch), m.max(), A), np.float32)
    for k, w in enumerate(W):
        g[k, : len(w)] = w
        c[k, : m[k]] = ch[k][4]
    f = lambda a: torch.from_numpy(a).to(dev)
    return f(g / 32), f(n), f(np.array([q[3] for q in ch], np.float32) / 100), f(c / 100), f(m)


def copy(data, teacher, out, d, layers, epochs, lr=1e-3):
    import torch, torch.nn.functional as F, school

    dev = 'mps' if torch.backends.mps.is_available() else 'cpu'
    sys.modules['__main__'].Net = school.Net
    net = school.wide(pickle.load(open(teacher, 'rb'))[0])
    C, W, G = [], [], []
    games = 0
    for f in sorted(glob.glob(data + '/*.pkl')):
        for g, ch, w in pickle.load(open(f, 'rb')):
            games += 1
            for t in (0, 1):
                C += ch[t]
                W += w[t]
                G += [games] * len(ch[t])
    pile = school.Pile(C)
    probs = np.concatenate(
        [
            school.soft(net.go(X), o, st)
            for X, o, st, _ in (pile.batch(np.arange(k, min(k + 2000, len(C)))) for k in range(0, len(C), 2000))
        ]
    )
    P0 = [probs[pile.at[k] : pile.at[k + 1]] for k in range(len(C))]
    G = np.array(G)
    u = np.unique(G)
    r = np.random.default_rng(1)
    val = np.isin(G, r.choice(u, max(1, len(u) // 10), replace=False))
    va = np.where(val)[0][:12000]
    size = np.array([len(w) for w in W])
    tr = np.where(~val)[0]
    torch.manual_seed(1)
    mind = build(d, layers).to(dev)
    op = torch.optim.AdamW(mind.parameters(), lr=lr, weight_decay=1e-3)
    B = 256
    total = epochs * (len(tr) // B)
    sch = torch.optim.lr_scheduler.OneCycleLR(op, lr, total_steps=total + epochs + 1, pct_start=0.1)
    H = -np.mean([float((p * np.log(p + 1e-9)).sum()) for p in (P0[i] for i in va)])
    print(
        f'{len(C)} 次选择，战场平均 {size.mean():.0f} 群（最多 {size.max()}），网络 {sum(p.numel() for p in mind.parameters())} 个数；老师自己的犹豫 {H:.3f}',
        flush=True,
    )

    def loss(i):
        g, n, x, c, m = tensors([C[k] for k in i], [W[k] for k in i], dev)
        l = torch.log_softmax(mind(g, n, x, c, m)[0], 1)
        p = np.zeros(l.shape, np.float32)
        for k, q in enumerate(i):
            p[k, : len(P0[q])] = P0[q]
        p = torch.from_numpy(p).to(dev)
        return -(p * l.clamp(min=-30)).sum(1).mean(), (l.argmax(1) == p.argmax(1)).float().mean()

    for ep in range(epochs):
        t = time.time()
        mind.train()
        order = r.permutation(tr)
        blocks = [b[np.argsort(size[b], kind='stable')] for b in np.array_split(order, max(1, len(order) // (B * 16)))]
        bs = [q for b in blocks for q in np.array_split(b, max(1, len(b) // B))]
        bs = [bs[k] for k in r.permutation(len(bs))]
        for i in bs:
            l, _ = loss(i)
            op.zero_grad()
            l.backward()
            torch.nn.utils.clip_grad_norm_(mind.parameters(), 1.0)
            op.step()
            sch.step()
        mind.eval()
        with torch.no_grad():
            e = np.mean([[z.item() for z in loss(q)] for q in np.array_split(va, max(1, len(va) // 512))], 0)
        print(f'  第 {ep + 1} 遍 {time.time() - t:.0f} 秒：和老师差 {e[0] - H:.4f}，最想买的一样 {100 * e[1]:.1f}%', flush=True)
    mind.save(out)
    torch.save({'net': mind.state_dict(), 'shape': mind.shape}, out + '.pt')


# Claude 下场打她时管用的打法，做成陪练：大脑@偏好#打仗的习惯
FOUND = {
    '偷袭': '@hover:0:9999:2+swarm:0:9999:1#raid=0.35,raidSize=5,feint=1,proxy=2',
    '断矿': '#raid=0.35,raidSize=5',
    '早冲': '@swarm:0:420:3#firstWave=800,waveStep=100,waveRatio=0.9',
    '憋重坦': '@swarm:60:200:2+heavy:200:9999:3#firstWave=8000,waveRatio=1.8',
}


def load(f, dev):
    import torch

    z = torch.load(f + '.pt', map_location=dev)
    m = build(*z['shape']).to(dev)
    m.load_state_dict(z['net'])
    return m


def store(m, f):
    import torch

    m.save(f)
    torch.save({'net': m.state_dict(), 'shape': m.shape}, f + '.pt')


def batches(C, W, ids, B, r=None):
    """差不多大的放一起，少补空位"""
    size = np.array([len(w) for w in W])
    order = ids if r is None else r.permutation(ids)
    out = [
        q
        for b in np.array_split(order, max(1, len(order) // (B * 16)))
        for b in [b[np.argsort(size[b], kind='stable')]]
        for q in np.array_split(b, max(1, round(len(b) / B)))
    ]
    return out if r is None else [out[k] for k in r.permutation(len(out))]


def many(jobs):
    with ThreadPoolExecutor(64) as ex:
        return list(ex.map(play, jobs))


def exam(f, rival, foe, guess, more, seeds, say):
    """和第七期打，再打 5 种偏科的对手；每张图同一个种子，看花法有没有跟着对手变"""
    import school, collections, arena

    J = [('对手', m, s, side, [f, rival] if side == 0 else [rival, f]) for s in seeds for m in names() for side in (0, 1)]
    W = {m: m + ':0:9999' for m in ('air', 'sea', 'wall', 'hover', 'swarm')}
    W['运气'] = 'air:0:9999:2.9'
    J += [
        ('招' + w, m, s, s % 2, [f, foe + FOUND[w]] if s % 2 == 0 else [foe + FOUND[w], f])
        for s in seeds
        for m in names()
        for w in FOUND
    ]
    J += [
        (w, m, s, s % 2, [f, foe + '@' + W[w]] if s % 2 == 0 else [foe + '@' + W[w], f])
        for s in seeds[:1]
        for m in names()
        for w in W
    ]
    r = many([(m, s, side, who, 0, guess, more) for _, m, s, side, who in J])
    V, P, top = collections.defaultdict(list), collections.defaultdict(dict), []
    for (w, m, s, side, _), (g, *_) in zip(J, r):
        V[w].append({'win': 1, 'loss': 0}.get(g.get('result'), 0.5))
        q = {}
        for _, ty, cost, born, *_ in g['deeds'][side]:
            q[ty] = q.get(ty, 0) + cost
            if 120 <= born < 600:
                P[w][ty] = P[w].get(ty, 0) + cost
        if q:
            top.append(max(q, key=q.get))
    far = lambda a, b: (
        50 * sum(abs(a.get(k, 0) / max(1, sum(a.values())) - b.get(k, 0) / max(1, sum(b.values()))) for k in {*a, *b})
    )
    T = [w for w in W if w != '运气']
    d = [far(P[a], P[b]) for i, a in enumerate(T) for b in T[:i]]
    main = collections.Counter(top).most_common(3)
    x = [g.get('result') for (w, *_), (g, *_) in zip(J, r) if w == '对手']
    v, u = np.mean(V['对手']), np.mean([np.mean(V[w]) for w in T])
    say(
        f"  考试 对第七期 {x.count('win')}胜{x.count('loss')}负{x.count('draw')}平；对偏科的 "
        + ' '.join(f'{w} {100 * np.mean(V[w]):.0f}%' for w in T)
        + "；对我的招 "
        + " ".join("%s %.0f%%" % (w, 100 * np.mean(V["招" + w])) for w in FOUND)
        + f"；花法差别 {np.mean(d):.0f}%（运气 {far(P['air'], P['运气']):.0f}%）；主力 "
        + ' '.join(f'{k}×{n}' for k, n in main)
        + f"/{len(top)}；出错 {sum(bool(g['error']) for g, *_ in r)}"
    )
    return float(v), float(u)


def test(f, tag, start, rival, guess, more, say):
    """每次都是同一套考题，双方随机度都是 0.3：对第七期、对起点、对原版 1.8 倍；再量花法会不会跟着对手变（偏科对手只在这里当尺子，不拿来练）"""
    import collections

    quick = os.environ.get('RW_SMOKE')
    N = names()[:2] if quick else names()
    S = [91000, 91001] if quick else list(range(91000, 91004))
    me = f + '~0.3'
    two = lambda side, a, b: [a, b] if side == 0 else [b, a]
    W = {k: k + ':0:9999' for k in ('air', 'sea', 'wall', 'hover', 'swarm')}
    W['运气'] = 'air:0:9999:2.9'
    J = [('第七期', m, s, side, two(side, me, rival + '~0.3'), 0) for s in S for m in N for side in (0, 1)] + [
        ('起点', m, s, side, two(side, me, start + '~0.3'), 0) for s in S for m in N for side in (0, 1)
    ]
    J += [('原版1.8倍', m, s, side, two(side, me, ''), 2) for s in S[:2] for m in N for side in (0, 1)] + [
        (w, m, S[0], i % 2, two(i % 2, me, rival + '@' + W[w] + '~0.3'), 0) for i, m in enumerate(N) for w in W
    ]
    r = many([(m, s, side, who, lv, guess, more) for _, m, s, side, who, lv in J])
    V, P, top, K = collections.defaultdict(list), collections.defaultdict(dict), [], collections.defaultdict(collections.Counter)
    for (w, m, s, side, _, _), (g, *_) in zip(J, r):
        V[w].append({'win': 1, 'loss': 0}.get(g.get('result'), 0.5))
        K[w][g.get('result')] += 1
        q = {}
        for _, ty, cost, born, *_ in g['deeds'][side]:
            q[ty] = q.get(ty, 0) + cost
            if 120 <= born < 600:
                P[w][ty] = P[w].get(ty, 0) + cost
        if q:
            top.append(max(q, key=q.get))
    far = lambda a, b: (
        50 * sum(abs(a.get(k, 0) / max(1, sum(a.values())) - b.get(k, 0) / max(1, sum(b.values()))) for k in {*a, *b})
    )
    T = [w for w in W if w != '运气']
    d = [far(P[a], P[b]) for i, a in enumerate(T) for b in T[:i]]
    wl = lambda w: f"{K[w]['win']}胜{K[w]['loss']}负{len(V[w]) - K[w]['win'] - K[w]['loss']}平"
    say(
        f"  考试（{tag}）：对第七期 {wl('第七期')}，对起点 {wl('起点')}，对原版1.8倍 {wl('原版1.8倍')}；花法差别 {np.mean(d):.0f}%（运气 {far(P['air'], P['运气']):.0f}%）；主力 "
        + ' '.join(f'{k}×{n}' for k, n in collections.Counter(top).most_common(3))
        + f"/{len(top)}；出错 {sum(bool(g['error']) for g, *_ in r)}"
    )


def learn(out, start, rival, guess, hands, rounds, n, lr, curious, lam, jobs, decay=0.9995):
    """自己打，自己练（干净信号）：只看输赢；对手只有她自己的旧版和原版 AI，不加任何人写的偏好或招数。
    每轮先量“两半对局算出的方向像不像”，再小步改；另存一份慢慢跟上的平均版本拿去考试。断了用同一条命令接着练"""
    import torch, school, arena

    os.nice(8)
    os.makedirs(out, exist_ok=True)
    out, start, rival, guess, hands = map(os.path.abspath, (out, start, rival, guess, hands))
    dev = 'mps' if torch.backends.mps.is_available() else 'cpu'
    L = open(out + '/过程.txt', 'a')
    say = lambda *x: (print(*x, flush=True), print(*x, file=L, flush=True))
    school.say = lambda *x: say(*x)
    arena.crew.start(jobs)
    more = [f'-Drwbrain.micro.{t}={hands}' for t in (0, 1)]
    raw = lambda r: f'{out}/脑{r:03d}.mind'
    avg = lambda r: f'{out}/平均{r:03d}.mind'
    if not os.path.exists(avg(0) + '.pt'):
        m0 = load(start, 'cpu')
        store(m0, raw(0))
        store(m0, avg(0))
        test(avg(0), '起点', start, rival, guess, more, say)
    at = max(int(f[-8:-5]) for f in glob.glob(out + '/平均[0-9][0-9][0-9].mind') if os.path.exists(f + '.pt'))
    past = pickle.load(open(out + '/裁判.pkl', 'rb')) if os.path.exists(out + '/裁判.pkl') else []
    ema = load(avg(at), dev)

    def fresh(r, by):
        """第 r 轮的 n 局，由第 by 版来打：四成和自己，四成和旧版，两成和原版"""
        R = random.Random(2000 + r)
        cur = raw(by)
        frozen = [raw(k) for k in range(max(0, by - 12), by)] + [start, rival]
        J = []
        N = names()
        t0 = time.time()
        for k in range(n):
            kind = R.choices('自旧原', [0.4, 0.4, 0.2])[0]
            side = k % 2
            foe = {'自': cur, '旧': R.choice(frozen) + '~0.3', '原': ''}[kind]
            J.append(
                (
                    N[k % len(N)],
                    100000 + 1000 * r + k // len(N),
                    side,
                    [cur, foe] if side == 0 else [foe, cur],
                    R.choice([1, 2, 2]) if kind == '原' else 0,
                    guess,
                    more,
                )
            )

        def lean(j):
            g, X, C, W = play(j)
            keep = [w.partition('~')[0] == cur for w in j[3]]
            return (
                g,
                X,
                [c if k else [] for c, k in zip(C, keep)],
                [w if k else [] for w, k in zip(W, keep)],
            )  # 对手的选择学不到东西，不占内存

        with ThreadPoolExecutor(64) as ex:
            return cur, list(ex.map(lean, J)), time.time() - t0

    side = ThreadPoolExecutor(1)
    coming = None
    for r in range(at + 1, rounds + 1):
        t0 = time.time()
        cur, D, took_ = coming.result() if coming else fresh(r, r - 1)
        t1 = time.time()
        coming = side.submit(fresh, r + 1, r - 1) if r < rounds else None  # 学的时候电脑不闲着：先用现在这版打下一轮
        for g, _, C, W in D:
            g['who'] = [os.path.basename(w) for w in g['who']]
        data = [(g, X, [[(*c, w) for c, w in zip(C[t], W[t])] for t in (0, 1)], '') for g, X, C, W in D if not g['error']]
        past = (past + [(g, X, [[], []], '') for g, X, _, _ in data])[-2500:]
        pickle.dump(past, open(out + '/裁判.tmp', 'wb'))
        os.replace(out + '/裁判.tmp', out + '/裁判.pkl')
        ref = school.judge(past)
        mine = os.path.basename(cur)
        C, V, G, _ = school.gains(data, ref, mine, lam)
        W = [c[5] for c in C]
        A = np.clip((V - V.mean()) / (V.std() + 1e-6), -3, 3)
        A = torch.from_numpy(((A - A.mean()) / A.std()).astype('f4')).to(dev)
        took = torch.from_numpy(np.array([c[1] for c in C], 'i8')).to(dev)
        mind = load(cur, dev)
        rr = np.random.default_rng(r)
        ids = np.arange(len(C))
        P0 = torch.zeros(len(C), device=dev)

        def odds(i):
            g, k, x, c, m = tensors([C[q] for q in i], [W[q] for q in i], dev)
            return torch.log_softmax(mind(g, k, x, c, m)[0], 1)

        with torch.no_grad():
            for i in batches(C, W, ids, 1024):
                P0[torch.from_numpy(i).to(dev)] = odds(i).gather(1, took[torch.from_numpy(i).to(dev), None])[:, 0]

        def direction(part):
            mind.zero_grad()
            for i in batches(C, W, part, 1024):
                j = torch.from_numpy(i).to(dev)
                (-(odds(i).gather(1, took[j, None])[:, 0] * A[j]).sum()).backward()
            return torch.cat([p.grad.flatten() for p in mind.parameters() if p.grad is not None])

        u = np.unique(G)
        h = np.isin(G, rr.choice(u, len(u) // 2, replace=False))
        a = direction(ids[h])
        b = direction(ids[~h])
        same = (a @ b / (a.norm() * b.norm())).item()
        del a, b
        mind.zero_grad()
        if raw(r - 1) != cur:
            mind = load(raw(r - 1), dev)  # 接着最新的学；上面的把握用的是当时打的那一版
        op = torch.optim.Adam(mind.parameters(), lr=lr, eps=1e-5)
        passes = 0
        far = 0
        for ep in range(6):
            kl, en = [], []
            for i in batches(C, W, ids, 1024, rr):
                j = torch.from_numpy(i).to(dev)
                l = odds(i)
                lp = l.gather(1, took[j, None])[:, 0]
                d = lp - P0[j]
                q = d.exp()
                e = -(l.exp() * l.clamp(min=-30)).sum(1).mean()
                loss = -torch.min(q * A[j], q.clamp(0.8, 1.2) * A[j]).mean() - curious * e
                op.zero_grad()
                loss.backward()
                torch.nn.utils.clip_grad_norm_(mind.parameters(), 0.5)
                op.step()
                kl.append(((q - 1) - d).mean())
                en.append(e)
                with torch.no_grad():
                    for x, y in zip(ema.parameters(), mind.parameters()):
                        x.mul_(decay).add_(y, alpha=1 - decay)
            passes += 1
            far = torch.stack(kl).mean().item()
            if far > 0.02:
                break
        won = lambda f: (lambda L: f"{sum((g.get('result') == 'win') for g in L)}/{len(L)}")(
            [g for g, *_ in data if f(g['who'][1 - g['side']])]
        )
        say(
            f"第 {r} 轮 {len(D)} 局 {took_:.0f} 秒（又等了 {t1 - t0:.0f} 秒），学 {time.time() - t1:.0f} 秒，出错 {sum(bool(g['error']) for g, *_ in D)}；{len(C)} 次选择，两半方向相似 {same:.2f}，过 {passes} 遍，改动 {far:.3f}，犹豫 {torch.stack(en).mean().item():.2f}；对原版 {won(lambda w: w == '')} 对旧版 {won(lambda w: '~' in w)}；{arena.crew.helped()}"
        )
        store(mind.cpu(), raw(r))
        store(ema.cpu(), avg(r))
        ema.to(dev)
        if r % 2 == 0 or r == rounds:
            test(avg(r), f'第 {r} 轮 平均版', start, rival, guess, more, say)
        if r == rounds:
            test(raw(r), f'第 {r} 轮 原样', start, rival, guess, more, say)


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('what')
    p.add_argument('rest', nargs='*')
    p.add_argument('--d', type=int, default=64)
    p.add_argument('--layers', type=int, default=2)
    p.add_argument('--epochs', type=int, default=12)
    p.add_argument('--rounds', type=int, default=20)
    p.add_argument('--games', type=int, default=300)
    p.add_argument('--lr', type=float, default=1e-4)
    p.add_argument('--curious', type=float, default=0.01)
    p.add_argument('--unit', type=float, default=0.15)
    p.add_argument('--lam', type=float, default=0.7)
    p.add_argument('--jobs', type=int, default=7)
    a = p.parse_args()
    q = a.rest
    if a.what == 'collect':
        collect(q[0], q[1], q[2], int(q[3]))
    elif a.what == 'copy':
        copy(q[0], q[1], q[2], a.d, a.layers, a.epochs)
    elif a.what == 'learn':
        learn(*q[:5], a.rounds, a.games, a.lr, a.curious, a.lam, a.jobs)  # 目录 起点.mind 第七期.buy 对手.guess 小脑.net
