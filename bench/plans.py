#!/usr/bin/env python3
"""Claude 的指挥方案和她打，找她的弱点。用法：bench/plans.py 输出.json 她的大脑 我用的大脑 对手.guess 小脑.net 种子数 起始种子 [方案 ...]
每个方案看着战报（只有我方该知道的）下命令，每 30 秒一次。这些只用来当陪练和找弱点，不进她的大脑。"""

import sys, os, re, json, time, argparse, threading, tempfile, shutil, collections

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import arena, grand
from concurrent.futures import ThreadPoolExecutor

AIR = ('c_heli', 'lightGun', 'gunShip', 'c_interc', 'bomber', 'missileAir', 'ampAir', 'dropship', 'spy')


def read(t):
    h = t.split('\n')[0]
    m = lambda l: {
        k.rstrip('?'): sum(int(v) for q, v in re.findall(r'(\w+\??)=(\d+)', l) if q.rstrip('?') == k.rstrip('?'))
        for k, _ in re.findall(r'(\w+\??)=(\d+)', l)
    }
    L = t.split('\n')
    a = re.match(r'(\d+):(\d+) money (-?\d+) income (\d+)/s army (\d+) state=(\w+) threat=(\d+)', h)
    foe = m(L[2].split('near our base')[0])
    return dict(
        t=int(a[1]) * 60 + int(a[2]),
        money=int(a[3]),
        income=int(a[4]),
        army=int(a[5]),
        state=a[6],
        threat=int(a[7]),
        us=m(L[1]),
        foe=foe,
        base=m(L[3]),
        close=int(re.search(r'near our base (\d+)', L[2])[1]),
        land='by land true' in h,
        free=int((re.search(r'free mines (\d+)', h) or [0, 0])[1]),
    )


def heavy(s):
    return sum(s['foe'].get(k, 0) for k in ('heavyTank', 'heavyHoverTank', 'mammothTank', 'heavyArtillery'))


def flying(s):
    return sum(v for k, v in s['foe'].items() if k.startswith(AIR))


def shield(s):
    return s['threat'] > 600 or s['close'] > 1500


def rush(s):
    return (
        'buy =landFactory:3 swarm:3;army ' + ('charge' if s['us'].get('c_tank', 0) >= 3 or s['t'] > 100 else 'hold')
        if s['t'] < 420
        else 'buy free;army free'
    )


def boom(s):
    return (
        'buy eco:3;army hold'
        if s['t'] < 200 and not shield(s)
        else 'buy heavy:2.5 eco:1;army ' + ('charge' if s['army'] > 7000 else 'hold')
    )


def wall(s):
    return (
        'buy eco:2 wall:1;army hold'
        if s['t'] < 180
        else 'buy wall:2 guns:2;army hold'
        if s['t'] < 540
        else 'buy guns:2 heavy:2;army ' + ('hold' if shield(s) else 'charge')
    )


def fly(s):
    return (
        'buy =airFactory:3 eco:2;army hold'
        if s['t'] < 120
        else 'buy air:3 ' + ('wall:3' if shield(s) else 'eco:1') + ';army ' + ('charge' if s['army'] > 4000 else 'hold')
    )


def tech(s):
    return (
        'knob upgradeAt=2,mineUpgrade=2,factoryUpgrade=3,t3Power=2500,t3Ratio=0.8,saveShare=1;buy eco:2;army hold'
        if s['t'] < 240
        else 'buy heavy:3;army ' + ('charge' if s['army'] > 8000 else 'hold')
    )


def sneak(s):
    return 'knob raid=0.35,raidSize=5,feint=1,proxy=2;buy hover:2 swarm:1;army free'


def cut(s):
    return 'knob raid=0.35,raidSize=5;buy free;army free'


def den(s):
    return 'knob proxy=2;buy free;army free'


def skim(s):
    return 'buy hover:2 swarm:1;army free'


def both(s):
    return 'knob raid=0.35,raidSize=5;' + rush(s)


def adapt(s):
    b = ['eco:2'] if s['free'] > 3 and s['t'] < 260 and not shield(s) else []
    if flying(s) >= 2:
        b += ['aa:2']
    if shield(s):
        b += ['wall:2.5', 'heavy:2']
    elif heavy(s) >= 3 and not flying(s):
        b += ['guns:1.5', 'wall:1', 'heavy:1.5']
    else:
        b += ['heavy:2']
    seen = sum(v * (900 if k.startswith('heavy') else 400) for k, v in s['foe'].items() if k not in ('builder', 'scout'))
    return 'buy ' + ' '.join(b) + ';army ' + ('hold' if shield(s) or s['army'] < 3000 or s['army'] < 1.2 * seen else 'charge')


def plain(s):
    return 'buy free;army free'


PLAN = {
    '照常（不指挥）': plain,
    '早冲': rush,
    '先富后强': boom,
    '塔阵远炮': wall,
    '空袭': fly,
    '攀科技': tech,
    '偷袭骚扰': sneak,
    '见招拆招': adapt,
    '只断矿': cut,
    '只偷建': den,
    '只悬浮轻兵': skim,
    '早冲加断矿': both,
}


def go(j):
    name, m, s, side = j
    f = PLAN[name]
    w = tempfile.mkdtemp(prefix='rwp-', dir='/tmp')
    d = w + '/c'
    os.makedirs(d)
    over = threading.Event()
    S = []

    def sit():
        n = 1
        while not over.is_set():
            p = f'{d}/report-{n}.txt'
            if not os.path.exists(p):
                time.sleep(0.02)
                continue
            x = read(open(p, encoding='utf-8').read())
            S.append(x)
            o = f(x) + ';wait 30'
            open(d + '/o', 'w').write(o.replace(';', '\n') + '\n')
            os.rename(d + '/o', f'{d}/order-{n}.txt')
            n += 1

    t = threading.Thread(target=sit, daemon=True)
    t.start()
    a = argparse.Namespace(work=w + '/g', min=25, plan='', versus='')
    os.makedirs(a.work)
    a.extra = lambda _: (
        [f'-Drwbrain.guess={G}', '-Drwbrain.rows=true', '-Drwbrain.fields=true', f'-Drwbrain.coach.{side}={d}']
        + [f'-Drwbrain.mind.{q}=fixed' for q in (0, 1)]
        + [f'-Drwbrain.buy.{side}={ME}', f'-Drwbrain.buy.{1 - side}={HER}']
        + [f'-Drwbrain.micro.{q}={H}' for q in (0, 1)]
    )
    g = arena.play((m, s, side, 0, a))
    over.set()
    t.join(2)
    import school

    C = [school.choices(f"{g['dir']}/log/team{q}.buys") for q in (0, 1)]
    D = school.deeds(g['dir'] + '/log', C)[1 - side]
    o = open(g['dir'] + '/out.txt', errors='replace').read()
    shutil.rmtree(w, ignore_errors=True)
    q = collections.Counter()
    for _, ty, cost, *_ in D:
        q[ty] += cost
    return dict(
        plan=name,
        map=m,
        seed=s,
        side=side,
        result=g.get('result'),
        minutes=g.get('minutes'),
        error=o[max(0, o.find('BRAIN ERROR')) :][:300] if g['error'] else '',
        hers=q.most_common(6),
        money=sum(x['money'] for x in S) / max(1, len(S)),
        seen=S,
    )


if __name__ == '__main__':
    out, HER, ME, G, H = [os.path.abspath(x) for x in sys.argv[1:6]]
    K, S0 = int(sys.argv[6]), int(sys.argv[7])
    P = sys.argv[8:] or list(PLAN)
    t = time.time()
    with ThreadPoolExecutor(int(os.environ.get('JOBS', 5))) as ex:
        R = list(ex.map(go, [(p, m, S0 + k, (i + k) % 2) for k in range(K) for i, m in enumerate(grand.names()) for p in P]))
    json.dump(R, open(out, 'w'), ensure_ascii=False)
    for p in P:
        r = [x for x in R if x['plan'] == p]
        w, l = sum(x['result'] == 'win' for x in r), sum(x['result'] == 'loss' for x in r)
        c = collections.Counter()
        for x in r:
            c.update(dict(x['hers']))
        T = sum(c.values()) or 1
        print(
            f"{p}：我 {w}胜{l}负{len(r) - w - l}平；她花钱 "
            + ' '.join(f'{k} {100 * v / T:.0f}%' for k, v in c.most_common(4))
            + f"；我平均闲钱 {sum(x['money'] for x in r) / len(r):.0f}"
        )
    e = [x['error'] for x in R if x['error']]
    print(f'{len(R)} 局 {time.time() - t:.0f} 秒，出错 {len(e)}', *e[:2])
