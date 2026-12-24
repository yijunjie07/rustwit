#!/usr/bin/env python3
"""在游戏自带的所有地图上跑一遍，确认我们的 AI 能接管每一种场合。
对战图：单号队对双号队，一边新大脑一边原版。任务/挑战/生存：玩家座位由原版 AI 代打，其余队伍由新大脑接管，再和全用原版比。"""

import argparse, os, re, subprocess, sys, tempfile, time, shutil, json

sys.dont_write_bytecode = True
from concurrent.futures import ThreadPoolExecutor
import arena

ap = argparse.ArgumentParser()
ap.add_argument('--maps', default='')
ap.add_argument('--kinds', default='skirmish,normal,challenge,survival')
ap.add_argument('--min', type=int, default=10)
ap.add_argument('--jobs', type=int, default=4)
ap.add_argument('--seed', type=int, default=1)
ap.add_argument('--skip2', action='store_true', help='跳过双人图')
ap.add_argument('--both', action='store_true', help='对战图两边各打一次')
ap.add_argument('--keep')
ap.add_argument('--prop', action='append', default=[], help='大脑设置，例如 rwbrain.buy=文件')
A = ap.parse_args()
P = arena.P
W = A.keep or tempfile.mkdtemp(prefix='rwe-', dir='/tmp')
os.makedirs(W, exist_ok=True)


def go(j):
    kind, m, teams = j
    d = f"{W}/{re.sub(r'[^A-Za-z0-9]', '', m)[:30]}-{teams.replace(',', '')[:8]}"
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d)
    for x in os.listdir(P + '/.game'):
        os.symlink(f'{P}/.game/{x}', f'{d}/{x}')
    cmd = [
        arena.JAVA,
        '-Xmx1100m',
        '-XX:+UseSerialGC',
        '-XX:TieredStopAtLevel=1',
        '-XX:+UnlockExperimentalVMOptions',
        '-XX:hashCode=2',
        '--add-opens',
        'java.base/java.lang=ALL-UNNAMED',
        '-Drwbrain.sync=true',
        f'-Drwbrain.teams={teams}',
        f'-Drwbrain.log={d}/log',
        *('-D' + x for x in A.prop),
        f'-javaagent:{arena.BUILD}/rw-brain-agent.jar',
        '-cp',
        f'{arena.BUILD}/arena:game-lib.jar:libs/*',
        'rwbrain.arena.Everywhere',
        f'maps/{kind}/{m}',
        str(A.seed),
        str(A.min),
        '2' if kind == 'skirmish' else '0',
    ]
    with open(d + '/out.txt', 'w') as f:
        try:
            subprocess.run(cmd, cwd=d, stdout=f, stderr=subprocess.STDOUT, timeout=240)
        except subprocess.TimeoutExpired:
            f.write('\nTIMEOUT\n')
    o = open(d + '/out.txt', errors='replace').read()
    e = re.search(r'^EVERY teams=(\d+) tick=(\d+) ms=(\d+) slowest=(\d+)', o, re.M)
    T = [
        dict(k=int(a), ally=int(b), start=int(s), units=int(u), worth=int(w), out=int(x), off=y == 'true', basic=z == 'true')
        for a, b, s, u, w, x, y, z in re.findall(
            r'^TEAM (\d+) ally=(-?\d+) start=(\d+) units=(\d+) worth=(\d+) money=-?\d+ out=(\d+) off=(\w+) basic=(\w+)', o, re.M
        )
    ]
    err = 'BRAIN ERROR' in o
    why = (
        (re.search(r'BRAIN ERROR.*', o) or re.search(r'.*(Exception|Error).*', o) or re.search('TIMEOUT', o) or [''])[0][:110]
        if err or not e
        else ''
    )
    return dict(
        kind=kind,
        map=m,
        teams=teams,
        T=T,
        bad=err or not e,
        why=why,
        minutes=int(e[2]) / 3600 if e else 0,
        ms=int(e[3]) if e else 0,
        slow=int(e[4]) if e else 0,
        logs=len([1 for _, _, f in os.walk(d + '/log') for x in f if x.endswith('.jsonl')]),
    )


ALL = ','.join(map(str, range(20)))
J = []
for kind in A.kinds.split(','):
    for m in sorted(os.listdir(f'{P}/.game/assets/maps/{kind}')):
        if not m.endswith('.tmx') or A.maps and not any(x in m for x in A.maps.split(',')) or A.skip2 and m.startswith('[p2]'):
            continue
        if kind == 'skirmish':
            J.append((kind, m, ','.join(str(k) for k in range(0, 20, 2))))
            J += [(kind, m, ','.join(str(k) for k in range(1, 20, 2)))] * A.both
        else:
            J += [(kind, m, ','.join(str(k) for k in range(1, 20))), (kind, m, 'none')]
if __name__ == '__main__':
    t = time.time()
    with ThreadPoolExecutor(A.jobs) as ex:
        R = list(ex.map(go, J))
    json.dump(R, open(W + '/results.json', 'w'), ensure_ascii=False)
    print(f'{len(R)} 局，{time.time() - t:.0f} 秒，出错 {sum(r["bad"] for r in R)}，记录在 {W}')
    for r in R:
        ours = set(r['teams'].split(',')) if r['teams'] != 'none' else set()
        a = [x for x in r['T'] if str(x['k']) in ours]
        b = [x for x in r['T'] if str(x['k']) not in ours]
        f = lambda v: f"{sum(not x['out'] for x in v)}/{len(v)}队 值{sum(x['worth'] for x in v) // 1000}k"
        print(
            ('坏 ' if r['bad'] else '   ')
            + f"{r['kind'][:4]} {r['map'][:34]:36}{r['minutes']:4.0f}分  新 {f(a):14} 原 {f(b):14} 最慢一步 {r['slow']}ms 总 {r['ms'] // 1000}s",
            '关' * sum(x['off'] for x in r['T']) + '简' * sum(x['basic'] for x in r['T']),
            r['why'],
        )
