#!/usr/bin/env python3
"""同一个脑子买兵，部队由我们指挥还是由原版 AI 指挥，哪个好。用法：bench/body.py 大脑.buy 对手.guess [种子数]"""

import sys, os, collections, argparse, tempfile, shutil

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import arena
from concurrent.futures import ThreadPoolExecutor

f, G = map(os.path.abspath, sys.argv[1:3])
K = int((sys.argv[3:] or [4])[0])
N = [
    m
    for m in sorted(os.listdir(arena.MAPS))
    if m.startswith('[p2]')
    and m.endswith('.tmx')
    and any(q in m for q in 'Beach,Big Is,Dire,Fire,Hills,Ice,Lake,Small,Two'.split(','))
]


def go(j):
    k, m, s, side, level = j
    both = k == '对打'
    a = argparse.Namespace(work=tempfile.mkdtemp(prefix='rws-', dir='/tmp'), min=25, plan='', versus='' if both else None)
    a.extra = lambda _: (
        [f'-Drwbrain.guess={G}', '-Drwbrain.body=true']
        + [f'-Drwbrain.mind.{t}=fixed' for t in (0, 1)]
        + [f'-Drwbrain.buy.{t}={f}' for t in ((0, 1) if both else (side,))]
        + ([f'-Drwbrain.body.{side}=vanilla'] if k != '我们的身体' else [])
    )
    g = arena.play((m, s, side, level, a))
    o = open(g['dir'] + '/out.txt', errors='replace').read()
    shutil.rmtree(a.work)
    return k, level, m, g.get('result'), g['error'], [l for l in o.split('\n') if 'AGENT body' in l]


J = [
    (k, m, s, side, lv)
    for s in range(17000, 17000 + K)
    for m in N
    for side in (0, 1)
    for k, lv in (('对打', 0), ('原版的身体', 1), ('我们的身体', 1))
]
with ThreadPoolExecutor(int(os.environ.get('JOBS', 5))) as ex:
    R = list(ex.map(go, J))
print('局数', len(R), '出错', sum(bool(r[4]) for r in R), R[0][5])
for k in ('对打', '原版的身体', '我们的身体'):
    c = collections.Counter(r[3] for r in R if r[0] == k)
    w, l = c['win'], c['loss']
    lo, hi = arena.wilson(w, max(1, w + l))
    print(
        {
            '对打': '原版身体 对 我们身体（同一个脑子）',
            '原版的身体': '原版身体 对 1.4倍原版',
            '我们的身体': '我们身体 对 1.4倍原版',
        }[k],
        f"{w}胜{l}负{c['draw']}平  分出胜负里赢 {100 * w / max(1, w + l):.0f}%（{100 * lo:.0f}–{100 * hi:.0f}）",
    )
