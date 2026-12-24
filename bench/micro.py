#!/usr/bin/env python3
"""教单个单位怎么打：战斗训练场一直开着，每一课所有单位共用同一个小网络，打完就学。
用法：bench/micro.py 目录 课数 [--want 每个场地每课多少步] [--from 起点.pt] [--jobs 6]"""

import argparse, glob, os, random, struct, subprocess, sys, tempfile, time, shutil, atexit
import numpy as np, torch, torch.nn as nn, torch.nn.functional as F

P = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
G = P + '/.game'
BUILD = os.environ.get('RW_BUILD', P + '/build')
ME, IT, K, STEPS, H, B, C = 38, 18, 8, 10, *map(int, os.environ.get('SIZE', '32,96,64').split(','))
SEEN = ME + 2 * K * IT
ACTS = STEPS + K
REC = np.dtype([('act', '>i4'), ('can', '>i4'), ('fr', '>i4'), ('en', '>i4'), ('lp', '>f4'), ('r', '>f4'), ('x', '>i2', (SEEN,))])
FIELDS = ['Hills', 'Lake (2p)', 'Big Isl', 'Fire', 'Two_cold', 'Dire', 'Beach', 'Ice Isl', 'Small_Is']


class Net(nn.Module):
    """和 Micro.java 里的一模一样；value=True 时只多一个“这仗会怎样”的输出，只在训练时用。"""

    def __init__(s, value=False):
        super().__init__()
        s.me = nn.Linear(ME, H)
        s.it = nn.ModuleList([nn.Linear(IT, H) for _ in range(2)])
        s.two = nn.Linear(H, H)
        s.q = nn.ModuleList([nn.Linear(H, H, bias=False) for _ in range(2)])
        s.big = nn.Linear(5 * H, B)
        s.mid = nn.Linear(B, C)
        s.out = nn.Linear(C, 1 if value else STEPS)
        s.value = value
        if not value:
            s.point = nn.Linear(C, H)
            nn.init.zeros_(s.out.weight)
            nn.init.zeros_(s.out.bias)
            s.out.bias.data[9] = 2.5  # 一开始多半和现在一样：压上去打
            nn.init.zeros_(s.point.weight)
            nn.init.zeros_(s.point.bias)

    def forward(s, x, fr, en, can=None):
        me = F.relu(s.me(x[:, :ME]))
        it = x[:, ME:].view(-1, 2, K, IT)
        parts = [me]
        foes = None
        idx = torch.arange(K, device=x.device)
        for side, n in ((0, fr), (1, en)):
            e = F.relu(s.two(F.relu(s.it[side](it[:, side]))))
            has = idx[None] < n[:, None]
            w = (e @ s.q[side](me)[:, :, None])[:, :, 0] / H**0.5
            w = w.masked_fill(~has, -1e9)
            w = torch.softmax(w, 1) * has
            parts += [(w[:, :, None] * e).sum(1), (e * has[:, :, None]).amax(1)]
            foes = e
        c = F.relu(s.mid(F.relu(s.big(torch.cat(parts, 1)))))
        if s.value:
            return s.out(c)[:, 0]
        l = torch.cat([s.out(c), (foes @ s.point(c)[:, :, None])[:, :, 0] / H**0.5], 1)
        return l.masked_fill(~can, -1e9)

    def save(s, f):
        t = lambda l: l.weight.detach().cpu().numpy().T.astype('>f4').tobytes()
        b = lambda l: l.bias.detach().cpu().numpy().astype('>f4').tobytes()
        with open(f + '.tmp', 'wb') as o:
            o.write(
                struct.pack('>iiii', 0x4D494333, H, B, C)
                + t(s.me)
                + b(s.me)
                + t(s.it[0])
                + t(s.it[1])
                + b(s.it[0])
                + b(s.it[1])
                + t(s.two)
                + b(s.two)
                + t(s.q[0])
                + t(s.q[1])
                + t(s.big)
                + b(s.big)
                + t(s.mid)
                + b(s.mid)
                + t(s.out)
                + b(s.out)
                + t(s.point)
                + b(s.point)
            )
        os.rename(f + '.tmp', f)


def tapes(files, gamma, lam):
    """每个单位一条线：读进来，再算每一步比预想好多少。"""
    recs, ends, died = [], [], []
    n = 0
    for f in files:
        b = open(f, 'rb').read()
        i = 0
        while i < len(b):
            m, d = struct.unpack_from('>ii', b, i)
            recs.append(np.frombuffer(b, REC, m, i + 8))
            i += 8 + m * REC.itemsize
            n += m
            ends.append(n)
            died.append(d)
        os.remove(f)
    return np.concatenate(recs), np.array(ends), np.array(died)


def field(d, k, seed, team='.3', wait='0', first=1):
    w = tempfile.mkdtemp(prefix='rwd-', dir='/tmp')
    [os.symlink(f'{G}/{x}', f'{w}/{x}') for x in os.listdir(G)]
    m = [x for x in sorted(os.listdir(G + '/assets/maps/skirmish')) if FIELDS[k % len(FIELDS)] in x and x.endswith('.tmx')][0]
    p = subprocess.Popen(
        [
            '/opt/homebrew/opt/openjdk/bin/java',
            '-Xmx900m',
            '-XX:+UseSerialGC',
            '-XX:+UnlockExperimentalVMOptions',
            '-XX:hashCode=2',
            '--add-opens',
            'java.base/java.lang=ALL-UNNAMED',
            '-Drwbrain.sync=true',
            '-Drwbrain.drill=true',
            '-Drwbrain.nofog=true',
            f'-Drwbrain.team={team}',
            f'-Drwbrain.wait={wait}',
            f'-Drwbrain.round={first}',
            f'-javaagent:{BUILD}/rw-brain-agent.jar',
            '-cp',
            f'{BUILD}/arena:game-lib.jar:libs/*',
            'rwbrain.brain.Drill',
            'maps/skirmish/' + m,
            str(seed),
            'school',
            d,
            str(k),
        ],
        cwd=w,
        stdin=subprocess.DEVNULL,
        stdout=open(f'{d}/field-{k}.txt', 'a'),
        stderr=subprocess.STDOUT,
    )
    atexit.register(lambda: (p.kill(), shutil.rmtree(w, True)))
    return p


def exam(net, foe, n=36, jobs=6, seed=900):
    """正式考试：同一份兵、交换位置各打一次，不掷骰子。"""
    ps = [
        subprocess.Popen(
            [P + '/bench/drill.sh', FIELDS[k % len(FIELDS)], str(seed + k), str(n // jobs), net, foe],
            stdout=subprocess.PIPE,
            text=True,
            stdin=subprocess.DEVNULL,
        )
        for k in range(jobs)
    ]
    w = l = d = 0
    m = []
    for p in ps:
        t = p.communicate()[0]
        try:
            v = dict(x.split('=') for x in t.split() if '=' in x)
            w += int(v['win'])
            l += int(v['loss'])
            d += int(v['draw'])
            m.append(float(v['margin']))
        except KeyError:
            print('  考试出错', t[-300:], flush=True)
    return w, l, d, sum(m) / max(1, len(m))


def main():
    a = argparse.ArgumentParser()
    a.add_argument('dir')
    a.add_argument('rounds', type=int)
    a.add_argument('--want', type=int, default=40000)
    a.add_argument('--start')
    a.add_argument('--jobs', type=int, default=6)
    a.add_argument('--lr', type=float, default=1.5e-3)
    a.add_argument('--ent', type=float, default=0.01)
    a.add_argument('--exam', type=int, default=120)
    a.add_argument('--mb', type=int, default=8192)
    a.add_argument('--team', default='.3')
    a.add_argument('--wait', default='0')
    a.add_argument('--rival', default='', help='考试时再和这个小脑打')
    a.add_argument('--every', type=int, default=20)
    a = a.parse_args()
    D = os.path.abspath(a.dir)
    os.makedirs(D, exist_ok=True)
    L = open(D + '/过程.txt', 'a')
    say = lambda *x: (print(*x, flush=True), print(*x, file=L, flush=True))
    dev = 'mps' if torch.backends.mps.is_available() else 'cpu'
    for f in glob.glob(D + '/round-*') + glob.glob(D + '/tape-*') + glob.glob(D + '/score-*'):
        os.remove(f)
    torch.manual_seed(1)
    random.seed(1)
    pi, vf = Net().to(dev), Net(True).to(dev)
    r0 = 0
    if os.path.exists(D + '/最新.pt'):
        a.start = D + '/最新.pt'  # 断了接着练
    if a.start:
        z = torch.load(a.start, map_location=dev)
        pi.load_state_dict(z['pi'])
        vf.load_state_dict(z['vf'])
        r0 = z.get('round', 0)
    os.nice(8)
    op = torch.optim.Adam([{'params': pi.parameters()}, {'params': vf.parameters(), 'lr': 1e-3}], lr=a.lr, eps=1e-5)
    first = r0 + 1 if a.start == D + '/最新.pt' else 1
    r0 = 0 if a.start == D + '/最新.pt' else r0
    if first > 1 and 'op' in z:
        op.load_state_dict(z['op'])
    say('网络', sum(p.numel() for p in pi.parameters()), '个数，设备', dev)
    ps = [field(D, k, random.randrange(10**6), a.team, a.wait, first) for k in range(a.jobs)]
    past = sorted(glob.glob(D + '/小脑-*.net'))
    gamma, lam = 0.99, 0.95
    for r in range(first, a.rounds + 1):
        curious = a.ent * max(0.08, 1 - 1.15 * r / a.rounds)  # 先多试，后收敛
        for g, base in zip(op.param_groups, (a.lr, 1e-3)):
            g['lr'] = base * max(0.15, 1 - r / a.rounds)
        t0 = time.time()
        now = f'{D}/now-{r}.net'
        pi.save(now)
        foes = ['self'] * 4 + ['crowd'] * 3 + ['dance'] + (random.choices(past, k=3) if past else [])
        with open(f'{D}/round.tmp', 'w') as f:
            f.write(f'{now} {a.want}\n' + '\n'.join(foes))
        os.rename(f'{D}/round.tmp', f'{D}/round-{r}.txt')
        fs = [f'{D}/tape-{r}-{k}.bin' for k in range(a.jobs)]
        while not all(map(os.path.exists, fs)):
            if any(p.poll() is not None for p in ps):
                say('有场地停了，看 field-*.txt')
                sys.exit(1)
            time.sleep(0.05)
        t1 = time.time()
        q, ends, died = tapes(fs, gamma, lam)
        n = len(q)
        X = torch.from_numpy(q['x'].astype('f4') / 4096).to(dev)
        fr = torch.from_numpy(q['fr'].astype('i8')).to(dev)
        en = torch.from_numpy(q['en'].astype('i8')).to(dev)
        act = torch.from_numpy(q['act'].astype('i8')).to(dev)
        can = torch.from_numpy(((q['can'].astype('i4')[:, None] >> np.arange(ACTS)) & 1).astype(bool)).to(dev)
        lp0 = torch.from_numpy(q['lp'].astype('f4')).to(dev)
        with torch.no_grad():
            v = (
                torch.cat([vf(X[i : i + 65536], fr[i : i + 65536], en[i : i + 65536]) for i in range(0, n, 65536)])
                .cpu()
                .numpy()
                .astype('f8')
            )
            lp = torch.log_softmax(pi(X[:20000], fr[:20000], en[:20000], can[:20000]), 1).gather(1, act[:20000, None])[:, 0]
            off = (lp - lp0[:20000]).abs().max().item()
        rew = q['r'].astype('f8')
        last = np.zeros(n, bool)
        last[ends - 1] = True
        dl = (rew + gamma * np.where(last, 0, np.append(v[1:], 0)) - v).tolist()
        la = last.tolist()
        adv = [0.0] * n
        g = 0.0
        for i in range(n - 1, -1, -1):
            g = dl[i] + (0.0 if la[i] else gamma * lam * g)
            adv[i] = g
        adv = np.array(adv, 'f4')
        ret = torch.from_numpy(adv + v.astype('f4')).to(dev)
        A = torch.from_numpy((adv - adv.mean()) / (adv.std() + 1e-6)).to(dev)
        ev = 1 - np.var(adv) / (np.var(adv + v) + 1e-9)
        kl = ent = 0
        steps = 0
        stop = False
        for ep in range(4):
            for idx in torch.randperm(n, device=dev).split(a.mb):
                l = torch.log_softmax(pi(X[idx], fr[idx], en[idx], can[idx]), 1)
                lp = l.gather(1, act[idx, None])[:, 0]
                d = lp - lp0[idx]
                ra = d.exp()
                e = -(l.exp() * l.clamp(min=-30)).sum(1).mean()
                loss = (
                    -torch.min(ra * A[idx], ra.clamp(0.8, 1.2) * A[idx]).mean()
                    - curious * e
                    + 0.5 * F.smooth_l1_loss(vf(X[idx], fr[idx], en[idx]), ret[idx])
                )
                op.zero_grad()
                loss.backward()
                nn.utils.clip_grad_norm_(pi.parameters(), 0.5)
                nn.utils.clip_grad_norm_(vf.parameters(), 1.0)
                op.step()
                steps += 1
            with torch.no_grad():
                kl = ((ra - 1) - d).mean().item()
                ent = e.item()
            if kl > 0.025:
                break
        sc = {}
        for f in glob.glob(f'{D}/score-{r}-*.txt'):
            for x in open(f):
                who, fair, m = x.split()
                sc.setdefault('旧的自己' if who.endswith('.net') else who, []).append(float(m))
            os.remove(f)
        cnt = np.bincount(q['act'].astype(int), minlength=ACTS) / n
        os.remove(f'{D}/round-{r}.txt')
        os.remove(now)
        if r % 5 == 1 or r % a.every == 0 or r == first:
            say(
                f'第 {r0 + r} 课 {n} 步 打{t1 - t0:.0f}秒 学{time.time() - t1:.0f}秒 看得准 {ev:.2f} 犹豫 {ent:.2f} 变化 {kl:.3f} 两边算的差 {off:.4f}  '
                + ' '.join(f'{k} {np.mean(x):+.2f}({len(x)})' for k, x in sorted(sc.items()) if k != 'self')
                + f'  走位{100 * cnt[:8].sum():.0f}% 停{100 * cnt[8]:.0f}% 压上{100 * cnt[9]:.0f}% 点名{100 * cnt[10:].sum():.0f}%'
            )
        if r % 5 == 0:
            torch.save({'pi': pi.state_dict(), 'vf': vf.state_dict(), 'op': op.state_dict(), 'round': r0 + r}, D + '/最新.tmp')
            os.replace(D + '/最新.tmp', D + '/最新.pt')
        if r % a.every == 0:
            f = f'{D}/小脑-{r0 + r:04d}'
            pi.save(f + '.net')
            torch.save({'pi': pi.state_dict(), 'vf': vf.state_dict(), 'round': r0 + r}, f + '.pt')
            past.append(f + '.net')
            past = past[-12:]
            for foe in ('crowd', a.rival or 'dance'):
                w, l, d, m = exam(f + '.net', foe, a.exam, a.jobs)
                say(f'  考试 对{os.path.basename(foe)}：{w}胜{l}负{d}平，{100 * w / max(1, w + l):.0f}%，多剩 {100 * m:+.0f}%')
    open(D + '/stop', 'w').close()
    [p.wait() for p in ps]
    os.remove(D + '/stop')


if __name__ == '__main__':
    main()
