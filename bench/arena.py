#!/usr/bin/env python3
"""成绩单：新大脑（1.0 倍收入）对原版 AI。
用法：bench/arena.py [--level 0,1,2] [--maps 名字片段,...] [--seeds 2] [--min 30] [--jobs 6] [--keep 目录]
level 是原版难度码：0=1.0 倍收入，1=1.4 倍，2=1.8 倍，3=3.7 倍。每个种子都会交换出生点各打一局。"""

import argparse, json, math, os, re, shutil, subprocess, sys, tempfile, time
from concurrent.futures import ThreadPoolExecutor

P = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import crew

BUILD = os.environ.get('RW_BUILD', P + '/build')  # 训练时指向冻结的副本
JAVA = os.environ.get('JAVA_BIN', '/opt/homebrew/opt/openjdk/bin') + '/java'
MAPS = os.path.join(P, '.game/assets/maps/skirmish')
LAND = ['Two_cold_sides', 'Hills_', 'Fire Bridge', 'Big Island', 'Dire_Straight', 'Lake']


def names(maps='Beach,Big Is,Dire,Fire,Hills,Ice,Lake,Small,Two'):
    """训练和考试用的双人图"""
    return [
        m
        for m in sorted(os.listdir(MAPS))
        if m.startswith('[p2]') and m.endswith('.tmx') and any(q in m for q in maps.split(','))
    ]


def wilson(w, n):
    if not n:
        return 0, 0
    z, p = 1.96, w / n
    d = 1 + z * z / n
    c = p + z * z / 2 / n
    h = z * math.sqrt(p * (1 - p) / n + z * z / 4 / n / n)
    return (c - h) / d, (c + h) / d


def jvm(props):
    """小脑和新大脑算得多，只对它们做深度优化；其余几乎不做：一局太短，编译花的时间比省的多（晚 10 倍再省 10% CPU）。结果完全相同"""
    if not any(x.startswith('-Drwbrain.micro.') or x.endswith('.mind') for x in props):
        return ['-XX:TieredStopAtLevel=1']
    return (
        [
            f'-XX:Tier4{k}={v}'
            for k, v in dict(
                InvocationThreshold=2000000, MinInvocationThreshold=1000000, CompileThreshold=4000000, BackEdgeThreshold=20000000
            ).items()
        ]
        + ['-XX:CompileCommand=quiet']
        + [f'-XX:CompileCommand=CompileThresholdScaling,rwbrain/brain/{c}.*,0.05' for c in ('World$Mind', 'Micro$Net')]
    )


def play(job):
    m, seed, side, level, a = job
    d = os.path.join(a.work, re.sub(r'\W', '', m)[:24] + f'-{seed}-{side}-{level}')
    os.makedirs(d)
    for x in os.listdir(P + '/.game'):
        os.symlink(f'{P}/.game/{x}', f'{d}/{x}')
    diff = ['0', str(level)] if side == 0 else [str(level), '0']
    foe = getattr(a, 'versus', None)  # 不是 None：对手也是新大脑，双方都是 1.0 倍收入
    if foe is not None:
        diff = ['0', '0']
    cmd = [
        JAVA,
        '-Xmx700m',
        '-XX:+UseSerialGC',
        *jvm(getattr(a, 'extra', lambda side: [])(side)),  # 一局很短，不做深度编译反而快 2.5 倍，结果相同
        '-XX:+UnlockExperimentalVMOptions',
        '-XX:hashCode=2',
        '--add-opens',
        'java.base/java.lang=ALL-UNNAMED',
        '-Drwbrain.sync=true',
        f'-Drwbrain.teams={side}' if foe is None else '-Drwbrain.teams=0,1',
        f'-Drwbrain.plan.{1 - side}={foe or ""}',
        f'-Drwbrain.log={d}/log',
        *getattr(a, 'extra', lambda side: [])(side),
        f'-Drwbrain.plan.{side}={a.plan}',
        f'-javaagent:{BUILD}/rw-brain-agent.jar',
        '-cp',
        f'{BUILD}/arena:game-lib.jar:libs/*',
        'rwbrain.arena.Arena',
        'maps/skirmish/' + m,
        str(seed),
        *diff,
        str(a.min),
    ]
    if crew.ON:
        crew.run(cmd, d, BUILD)
    else:
        with open(d + '/out.txt', 'w') as f:
            try:
                subprocess.run(cmd, cwd=d, stdout=f, stderr=subprocess.STDOUT, timeout=300)
            except subprocess.TimeoutExpired:
                f.write('\nTIMEOUT\n')
    o = open(d + '/out.txt', errors='replace').read()
    r = re.search(r'^ARENA winner=(-?\d) tick=(\d+) ms=(\d+)', o, re.M)
    g = dict(map=m, seed=seed, side=side, level=level, dir=d, error='BRAIN ERROR' in o or not r)
    if r:
        w = int(r[1])
        g.update(result='win' if w == side else 'draw' if w < 0 else 'loss', minutes=int(r[2]) / 3600, ms=int(r[3]))
        if q := re.search(r'^RICH (\d+) (\d+)', o, re.M):
            g['rich'] = round(math.log(int(q[1]) / int(q[2])), 2)
        g['stat'] = [
            (int(t), n, int(c), k, int(b), int(x))
            for t, n, c, k, b, x in re.findall(r'^STAT (\d) (\S+) (\d+) ([bu]) (\d+) (\d+)', o, re.M)
        ]
    return g


def rich(stat):
    """打完时双方家底差多少（对数，0 号位减 1 号位）：打不出胜负的局也能看出谁占优。
    只给旧程序用：它把空的运输船也算进去；新程序在 Arena 里算好了（RICH）"""
    w = [500.0 + sum(c * (b - x) for t, _, c, _, b, x in stat if t == k) for k in (0, 1)]
    return round(math.log(max(w[0], 1) / max(w[1], 1)), 2)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--level', default='0')
    ap.add_argument('--maps', default=','.join(LAND))
    ap.add_argument('--seeds', type=int, default=2)
    ap.add_argument('--first', type=int, default=1)
    ap.add_argument('--min', type=int, default=30)
    ap.add_argument('--jobs', type=int, default=4)
    ap.add_argument('--keep')
    ap.add_argument('--versus', help='对手也用新大脑，这里写它的基因；空字符串=默认打法')
    ap.add_argument('--plan', default='', help='基因，如 raid=0.2,firstWave=1500')
    ap.add_argument('--mind', help='我方用学出来的指挥官（.mind 文件）')
    a = ap.parse_args()
    if a.mind:
        mind = os.path.abspath(a.mind)
        a.extra = lambda side: [f'-Drwbrain.mind.{side}={mind}']
    a.work = tempfile.mkdtemp(prefix='rwa-', dir='/tmp')
    names = [
        m
        for m in sorted(os.listdir(MAPS))
        if m.startswith('[p2]') and m.endswith('.tmx') and any(q in m for q in a.maps.split(','))
    ]
    jobs = [
        (m, s, side, int(l), a)
        for s in range(a.first, a.first + a.seeds)
        for l in a.level.split(',')
        for m in names
        for side in (0, 1)
    ]
    t0 = time.time()
    with ThreadPoolExecutor(a.jobs) as ex:
        G = list(ex.map(play, jobs))
    print(f'{len(G)} 局，用时 {time.time() - t0:.0f} 秒')
    for l in sorted({g['level'] for g in G}):
        L = [g for g in G if g['level'] == l]
        w = sum(g.get('result') == 'win' for g in L)
        lo, hi = wilson(w, len(L))
        print(
            f"\n对{'原版 ' + str([1.0, 1.4, 1.8, 3.7][l]) + ' 倍收入' if a.versus is None else '新大脑（' + (a.versus or '默认') + '），同收入'}：胜 {w}  负 {sum(g.get('result') == 'loss' for g in L)}  未分 {sum(g.get('result') == 'draw' for g in L)}  出错 {sum(g['error'] for g in L)}  胜率 {100 * w / len(L):.0f}%（95% 范围 {100 * lo:.0f}–{100 * hi:.0f}%）"
        )
        for m in names:
            print(
                '  ',
                m[4:26].ljust(23),
                ' '.join(
                    {'win': '胜', 'loss': '负', 'draw': '平'}.get(g.get('result'), '错') + f"{g.get('minutes', 0):.0f}"
                    for g in L
                    if g['map'] == m
                ),
            )
        for who, sel in (
            ('新大脑', lambda g, t: t == g['side']),
            ('原版' if a.versus is None else '对手', lambda g, t: t != g['side']),
        ):
            tot = {}
            for g in L:
                for t, n, c, k, b, x in g.get('stat', []):
                    if k == 'u' and sel(g, t):
                        v = tot.setdefault(n, [0, 0, c])
                        v[0] += b
                        v[1] += x
            s = sum(v[0] * v[2] for v in tot.values()) or 1
            sc = tot.get('scout', [0, 0, 700])
            print(
                f"   {who}：侦察兵每局 {sc[0] / len(L):.1f} 个，占造兵开支 {100 * sc[0] * 700 / s:.1f}%；",
                ' '.join(f'{n}×{v[0] / len(L):.0f}' for n, v in sorted(tot.items(), key=lambda q: -q[1][0] * q[1][2])[:6]),
            )
    if a.keep:
        os.makedirs(a.keep, exist_ok=True)
        for g in G:
            shutil.copytree(
                g['dir'] + '/log', os.path.join(a.keep, os.path.basename(g['dir'])), dirs_exist_ok=True
            ) if os.path.isdir(g['dir'] + '/log') else None
            shutil.copy(g['dir'] + '/out.txt', os.path.join(a.keep, os.path.basename(g['dir']) + '.txt'))
        json.dump(
            [{k: v for k, v in g.items() if k != 'dir'} for g in G], open(a.keep + '/results.json', 'w'), ensure_ascii=False
        )
    shutil.rmtree(a.work)


if __name__ == '__main__':
    main()
