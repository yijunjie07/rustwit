#!/usr/bin/env python3
"""并肩作战：2 对 2，两边各有一个她和一个队友；一边的她会配合队友，另一边的不会，其余完全一样。
队友可以是原版 AI（--pal 原版，难度 --level），也可以是另一个她（--pal 她）。两个出生点换着坐。
用法：RW_BUILD=…/build bench/allies.py 目录 [--pal 原版] [--level 1] [--seeds 2] [--cloud inf]    断了接着打"""

import argparse, json, os, re, shutil, subprocess, sys, tempfile, threading, time

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np

import arena, atlas, cloud, crew, general

LEAD = general.B + '指挥-模仿.mind'


def play(j):
    """m 图；aware：0 号和 1 号里谁会配合；pal：2、3 号是谁"""
    m, seed, aware, pal, level, minutes, extra, how, *way = j
    d = tempfile.mkdtemp(prefix='rwally-', dir='/tmp') + '/g'
    os.makedirs(d)
    try:
        for x in os.listdir(arena.P + '/.game'):
            os.symlink(f'{arena.P}/.game/{x}', f'{d}/{x}')
        x = [f'-Drwbrain.guess={general.GUESS}', '-Drwbrain.hold=8', f'-Drwbrain.level={level}']
        for t in (0, 1, 2, 3) if pal == '她' else (0, 1):
            x += [f'-Drwbrain.buy.{t}={general.BRAIN}', f'-Drwbrain.heat.{t}=0.3', f'-Drwbrain.micro.{t}={general.HANDS}']
            x += [f'-Drwbrain.general.{t}={LEAD}', f'-Drwbrain.calm.{t}=0.3']
            new = way and way[0] and t % 2 == aware  # 比的是两种打法，不是会不会配合
            genes = [f'allies={how if new or not way and t % 2 == aware else 0}', extra, way[0][0](t)[1] if new else '']
            x += [f'-Drwbrain.plan.{t}=' + ','.join(filter(None, genes))] + (way[0][0](t)[0] if new else [])
        cmd = [arena.JAVA, '-Xmx1100m', '-XX:+UseSerialGC', *arena.jvm(x), '-XX:+UnlockExperimentalVMOptions', '-XX:hashCode=2']
        cmd += ['--add-opens', 'java.base/java.lang=ALL-UNNAMED', '-Drwbrain.sync=true']
        cmd += [f'-Drwbrain.teams={"0,1,2,3" if pal == "她" else "0,1"}', f'-Drwbrain.log={d}/log', *x]
        cmd += [f'-javaagent:{arena.BUILD}/rw-brain-agent.jar', '-cp', f'{arena.BUILD}/arena:game-lib.jar:libs/*']
        cmd += ['rwbrain.arena.Everywhere', 'maps/skirmish/' + m, str(seed), str(minutes), '2']
        if crew.ON:
            crew.run(cmd, d, arena.BUILD)
        else:
            with open(d + '/out.txt', 'w') as f:
                try:
                    subprocess.run(cmd, cwd=d, stdout=f, stderr=subprocess.STDOUT, timeout=300)
                except subprocess.TimeoutExpired:
                    f.write('\nTIMEOUT\n')
        o = open(d + '/out.txt', errors='replace').read()
        T = re.findall(r'^TEAM (\d+) ally=(-?\d+) start=\d+ units=(\d+) worth=(\d+) money=-?\d+ out=(\d+)', o, re.M)
        e = re.search(r'^EVERY teams=(\d+) tick=(\d+) ms=(\d+)', o, re.M)
        if not e or 'BRAIN ERROR' in o or len(T) != 4:
            return dict(error=True, why=o[-300:])
        w = [sum(int(q[3]) for q in T if int(q[1]) == s) + 1000 for s in (0, 1)]
        dead = [all(int(q[4]) > 0 for q in T if int(q[1]) == s) for s in (0, 1)]
        lead = np.log(w[aware] / w[1 - aware])
        score = 1.0 if dead[1 - aware] else 0.0 if dead[aware] else 1.0 if lead > 0.4 else 0.0 if lead < -0.4 else 0.5
        tale = (
            ''.join(open(f'{d}/log/{f}').read() for f in sorted(os.listdir(d + '/log')) if f'team{aware}-复盘' in f)
            if os.path.isdir(d + '/log')
            else ''
        )
        return dict(
            error=False,
            score=score,
            lead=round(float(lead), 2),
            minutes=int(e[2]) / 3600,
            ms=int(e[3]),
            done=any(dead),
            tale=tale,
        )
    finally:
        shutil.rmtree(os.path.dirname(d), ignore_errors=True)


def main():
    p = argparse.ArgumentParser()
    p.add_argument('out')
    p.add_argument('--pal', default='原版')
    p.add_argument('--level', type=int, default=1, help='原版队友的难度：0=1.0 倍收入，1=1.4 倍，2=1.8 倍')
    p.add_argument('--seeds', type=int, default=2)
    p.add_argument('--first', type=int, default=700000)
    p.add_argument('--min', type=int, default=25)
    p.add_argument('--maps', default='')
    p.add_argument('--extra', default='', help='两边的她都加的数字，例如 wing=1000')
    p.add_argument('--way', help='改成比打法：地图目录,打法册.npz,名字；一边用它，另一边是原来的她，两边都不配合队友')
    p.add_argument('--how', type=int, default=3, help='1 只看得见、不抢矿；2 打仗时也算上队友；3 还可以去会合')
    p.add_argument('--jobs', type=int, default=4)
    p.add_argument('--cloud', type=float, default=0)
    a = p.parse_args()
    os.makedirs(a.out, exist_ok=True)
    hold, box, mu = atlas.lock(a.out), a.out + '/对局.jsonl', threading.Lock()
    R = [json.loads(l) for l in open(box) if l.endswith('\n')] if os.path.exists(box) else []
    have = {tuple(q['key']) for q in R}
    N = [
        m
        for m in sorted(os.listdir(arena.MAPS))
        if m.startswith('[p4]') and m.endswith('.tmx') and any(q in m for q in a.maps.split(','))
    ]
    if a.cloud:
        cloud.SKIP += ['*.jsonl', '*.csv', '*.buys', '*.orders', '*.grounds', '*.fields']
        cloud.start(a.cloud)

    def one(k):
        m, s, t = k
        g = play((m, s, t, a.pal, a.level, a.min, a.extra, 0 if way else a.how, *([way] if way else [])))
        if g.pop('error'):
            print('!! 出错', m, s, g.get('why', '')[-200:], flush=True)
            return
        with mu, open(box, 'a') as f:
            f.write(json.dumps(dict(key=k, **g), ensure_ascii=False) + '\n')
            R.append(dict(key=k, **g))

    way = None
    if a.way:
        d, book, name = a.way.split(',')
        M, z = atlas.Map(d), np.load(book)[name]
        way = [lambda t: (M.options(t, [z]), M.genes(z))]
    t0 = time.time()
    J = [(m, s, t) for s in range(a.first, a.first + a.seeds) for m in N for t in (0, 1)]
    general.many([k for k in J if k not in have], a.jobs, one)
    v, l = np.array([q['score'] for q in R]), np.array([q['lead'] for q in R])
    line = (
        f'{"新打法" if way else "会配合"}的一边：{len(v)} 局，得分 {100 * v.mean():.1f}% ±{196 * v.std() / len(v) ** 0.5:.1f}；家底领先 {l.mean():+.2f} ±{1.96 * l.std() / len(l) ** 0.5:.2f}；'
        f'打完的 {sum(q["done"] for q in R)}；平均 {np.mean([q["minutes"] for q in R]):.1f} 分钟；{time.time() - t0:.0f} 秒'
    )
    print(line, flush=True)
    print(line, file=open(a.out + '/结果.txt', 'a'))
    del hold


if __name__ == '__main__':
    main()
