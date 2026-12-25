#!/usr/bin/env python3
"""奖罚系统：每打掉一个单位，值多少分 = 当时胜率变了多少。我加多少，对手就减多少。
分数不写死：同一个单位，开局和后期不一样，领先和落后也不一样，全由“裁判”从输赢里学。
bench/ledger.py play 目录 --games 2000 --cloud inf   她打自己，记下谁在什么时候被谁打掉
bench/ledger.py worth 目录                           各种单位在不同时候值几分，账对不对得上
bench/ledger.py check 目录 --money|--worth           分数准不准：说好的命令，在没学过的对局上是不是真的好
要用带记录功能的程序：RW_BUILD=…/build"""

import argparse, bisect, collections, os, pickle, sys, time

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np

import arena, cloud, general, referee, squads
from records import H, OWN

Tight = general.Tight  # 存档里用到
WINDOWS = (30, 60, 120)  # 下令后看多少秒；先亏后赚的打法要看久一点
AIR = 'helicopter interceptor gunship bomber dropship jet airship fighter plane'.split()
SEA = 'ship submarine boat carrier destroyer missileShip hydro'.split()


def slot(kind):
    """这种单位算在家底的哪一格：(第几格, 数个数还是算价钱)"""
    n = kind.lower()
    if n.startswith('extractor'):
        return (3 if 't3' in n else 2 if 't2' in n else 1), 0
    if n.startswith('builder') or n.startswith('combatengineer'):
        return 4, 0
    if 'factory' in n:
        return (6 if n.startswith('air') else 7 if n.startswith('sea') else 5), 0
    if 'turret' in n or 'antiair' in n or 'artillery_turret' in n:
        return 12, 1.3
    if any(q in n for q in AIR):
        return 10, 1
    if any(q.lower() in n for q in SEA):
        return 11, 1
    return 9, 1


def raw(d, n):
    """一局的原始记录。kills：[秒, 哪边丢的, 编号, 类型, 造价, {谁打的: 占多少}]；orders：每边每次下令 [秒, 小队里有谁]"""
    kills = []
    for l in open(d + '/log/kills.csv'):
        s, t, u, kind, cost, by = l.rstrip('\n').split(',')
        kills.append(
            (int(s), int(t), int(u), kind, int(cost), {int(a): int(p) / 100 for a, p in (q.split(':') for q in by.split())})
        )
    orders = []
    for t in (0, 1):
        f = f'{d}/log/team{t}.squads.csv'
        L = open(f).read().split('\n')[:-1] if os.path.exists(f) else []
        assert len(L) == n[t], f'小队记录 {len(L)} 行，命令 {n[t]} 次'
        orders.append([(int(q[0]), np.array(q[-1].split(), 'i8')) for q in (l.split(',') for l in L)])
    units = [l.rstrip('\n').split(',') for l in open(d + '/log/units.csv')]
    buys = [open(f'{d}/log/team{t}.done.csv').read() if os.path.exists(f'{d}/log/team{t}.done.csv') else '' for t in (0, 1)]
    return dict(kills=kills, orders=orders, units=units, buys=buys)


def play(out, n, mind, jobs, first):
    os.makedirs(out, exist_ok=True)
    N, old = arena.names(), general.read

    def read(d, mine):
        X, R = old(d, mine)
        try:
            k = [len(c) for c, _ in R]
            return X, (R, squads.fates(d, k), raw(d, k))
        except (OSError, AssertionError, ValueError) as x:
            print('!! 记录不对：', x, flush=True)
            return X, (R, None, None)

    general.read = read
    her = (general.BRAIN, os.path.abspath(mind), f'0.3/{general.HEAT}', '')
    J = [(N[k % len(N)], first + k // len(N), [her, her], ['-Drwbrain.early=4', '-Drwbrain.fates=true']) for k in range(n)]
    t = time.time()

    def one(j):
        g, (R, F, L) = general.play(j, [True, True])
        g['fates'], g['ledger'] = F, L
        return g, g.pop('rows'), R, ''

    data = general.many(J, jobs, one)
    good = [q for q in data if not q[0]['error'] and q[0]['ledger']]
    with open(out + '/局.pkl.tmp', 'wb') as f:
        pickle.dump(good, f, protocol=5)
    os.replace(out + '/局.pkl.tmp', out + '/局.pkl')
    print(
        f'{len(good)}/{n} 局能用，{time.time() - t:.0f} 秒，打掉 {sum(len(q[0]["ledger"]["kills"]) for q in good)} 个单位',
        flush=True,
    )


def less(x, kind, cost):
    """家底里少了这一个"""
    i, per = slot(kind)
    x = x.copy()
    x[i] = max(0, x[i] - 1) if not per else np.log1p(max(0, np.expm1(x[i]) - cost * per / 500))
    return x


def worth(data):
    """每个被打掉的单位值多少：[每局 [分数（百分点）]]。裁判只评它没学过的那一半对局，免得自己给自己打分"""
    half = len(data) // 2
    ref = [referee.judge(data[half:]), referee.judge(data[:half])]
    out, win = [[] for _ in data], lambda r, z: 1 / (1 + np.exp(-r.go(np.stack(z).astype('f4')).ravel()))
    for n, ts, both, _ in referee.games_of(data):
        K, Z = data[n][0]['ledger']['kills'], []
        for s, t, _, kind, cost, _ in K:
            i = max(0, bisect.bisect_right(ts, s) - 1)
            a, b = both[t][i], both[1 - t][i]
            c = a.copy()
            c[H : H + OWN] = less(a[H : H + OWN], kind, cost)
            for p, q in ((a, b), (b, a), (c, b), (b, c)):
                Z.append(referee.books(p[None], q[None])[0])
        if K:
            v = win(ref[int(n >= half)], Z).reshape(-1, 4)
            out[n] = np.maximum(0, 50 * (v[:, 0] - v[:, 2] + v[:, 3] - v[:, 1]))  # 两边看到的平均；丢东西不会加分
    return out


def fates(g, V):
    """每次下令后，这个小队打掉的和自己丢掉的，各值几个百分点的胜率：[次数, 窗口, (打掉, 损失)]"""
    L, r = g['ledger'], []
    by, lost = collections.defaultdict(list), collections.defaultdict(list)
    for (s, _, u, _, _, who), v in zip(L['kills'], V):
        lost[u].append((s, v))
        for a, p in who.items():
            by[a].append((s, v * p))
    for t in (0, 1):
        z = np.zeros((len(L['orders'][t]), len(WINDOWS), 2), 'f4')
        for k, (s, us) in enumerate(L['orders'][t]):
            for u in us.tolist():
                for c, M in enumerate((by, lost)):
                    for at, v in M.get(u, ()):
                        if at >= s:
                            for q, w in enumerate(WINDOWS):
                                if at - s <= w:
                                    z[k, q, c] += v
        r.append(z)
    return r


def show(data, V):
    T, S = collections.defaultdict(list), collections.Counter()
    for q, v in zip(data, V):
        for k, x in zip(q[0]['ledger']['kills'], v):
            T[k[3], sum(k[0] >= m * 60 for m in (3, 6, 10))].append(x)
            S[k[3]] += 1
    print('  每打掉一个，值几分（胜率的百分点）   0–3 分   3–6 分   6–10 分   10 分以后')
    for kind, n in S.most_common(26):
        c = [T[kind, p] for p in range(4)]
        print(
            f'  {kind:<24}{n:>7} 个 格{slot(kind)[0]:<3}',
            '  '.join(f'{np.mean(x):6.1f}' if len(x) >= 20 else '     —' for x in c),
        )
    e = {n: e for n, _, _, e in referee.games_of(data)}
    net = np.array([sum(x if k[1] == 1 else -x for k, x in zip(data[n][0]['ledger']['kills'], V[n])) for n in e])
    won = np.array([e[n][0] for n in e])
    side = np.abs(won - 0.5) > 0.2
    print(f'  对账：一局里净得分高的一边，{100 * np.mean((net > 0)[side] == (won > 0.5)[side]):.0f}% 最后赢了')


def main():
    p = argparse.ArgumentParser()
    p.add_argument('do', choices=['play', 'worth', 'check'])
    p.add_argument('out')
    p.add_argument('--mind', default=arena.P + '/大脑/指挥-模仿.mind')
    p.add_argument('--games', type=int, default=2000)
    p.add_argument('--first', type=int, default=820000)
    p.add_argument('--jobs', type=int, default=4)
    p.add_argument('--cloud', type=float, default=0)
    p.add_argument('--part', type=float, default=1)
    p.add_argument('--money', action='store_true', help='对照：按造价算，不按胜率算')
    a = p.parse_args()
    general.HOLD = 8  # 和 squads.py、考试一样：命令坚持 8 秒
    if a.do == 'play':
        if a.cloud:
            cloud.SKIP += ['*.buys', '*.fields', '*deeds.csv']
            cloud.start(a.cloud)
        return play(a.out, a.games, a.mind, a.jobs, a.first)
    with open(a.out + '/局.pkl', 'rb') as f:
        data = pickle.load(f)
    V = worth(data)
    if a.do == 'worth':
        return show(data, V)
    box = a.out + ('/按造价' if a.money else '/按胜率')
    os.makedirs(box, exist_ok=True)
    for q, v in zip(data, V):
        v = [k[4] for k in q[0]['ledger']['kills']] if a.money else [125 * x for x in v]  # 换成和造价差不多大的数，两种才好比
        q[0]['fates'] = fates(q[0], v)
    with open(box + '/局.pkl', 'wb') as f:
        pickle.dump(data, f, protocol=5)
    del data
    squads.WINDOWS = WINDOWS
    squads.check(box, a.mind, a.part)


if __name__ == '__main__':
    main()
