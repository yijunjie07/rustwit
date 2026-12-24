#!/usr/bin/env python3
"""小脑在正式对局里值多少：同一个大脑，一方有微操一方没有。用法：bench/hands.py 大脑.buy 对手.guess 小脑.net [种子数] [起始种子]"""

import sys, os, collections, argparse, tempfile, shutil

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import arena
from concurrent.futures import ThreadPoolExecutor

f, G, M = map(os.path.abspath, sys.argv[1:4])
K = int((sys.argv[4:] or [2])[0])
S = int((sys.argv[5:] or [18000])[0])
N = [
    m
    for m in sorted(os.listdir(arena.MAPS))
    if m.startswith('[p2]')
    and m.endswith('.tmx')
    and any(q in m for q in 'Beach,Big Is,Dire,Fire,Hills,Ice,Lake,Small,Two'.split(','))
]
KIND = ('对打',) if os.environ.get('ONLY') else ('对打', '有微操 对 1.8 倍原版', '没有微操 对 1.8 倍原版')


def go(j):
    k, m, s, side = j
    both = k == '对打'
    a = argparse.Namespace(work=tempfile.mkdtemp(prefix='rws-', dir='/tmp'), min=25, plan='', versus='' if both else None)
    a.extra = lambda _: (
        [f'-Drwbrain.guess={G}']
        + [f'-Drwbrain.mind.{t}=fixed' for t in (0, 1)]
        + [f'-Drwbrain.buy.{t}={f}' for t in ((0, 1) if both else (side,))]
        + ([f'-Drwbrain.micro.{side}={M}'] if k != '没有微操 对 1.8 倍原版' else [])
    )
    g = arena.play((m, s, side, 0 if both else 2, a))
    g['hands'] = [
        int(x) for x in __import__('re').findall(r'MICRO took (\d+)', open(g['dir'] + '/out.txt', errors='replace').read())
    ]
    shutil.rmtree(a.work)
    return k, m, g.get('result'), g['error'], g.get('ms', 0), g['hands'], g.get('stat', []), side


J = [(k, m, s, side) for s in range(S, S + K) for m in N for side in (0, 1) for k in KIND]
with ThreadPoolExecutor(int(os.environ.get('JOBS', 8))) as ex:
    R = list(ex.map(go, J))
print('局数', len(R), '出错', sum(bool(r[3]) for r in R))
for k in KIND:
    q = [r for r in R if r[0] == k]
    c = collections.Counter(r[2] for r in q)
    w, l = c['win'], c['loss']
    lo, hi = arena.wilson(w, max(1, w + l))
    print(
        {'对打': '有微操 对 没有微操'}.get(k, k),
        f"{w}胜{l}负{c['draw']}平  分出胜负里赢 {100 * w / max(1, w + l):.0f}%（{100 * lo:.0f}–{100 * hi:.0f}）每局 {sum(r[4] for r in q) / len(q) / 1000:.1f} 秒  小脑每局做决定 {sum(sum(r[5]) for r in q) / len(q):.0f} 次",
    )
    if k == '对打':
        for who, pick in (('有微操', lambda r, t: t == r[7]), ('没有微操', lambda r, t: t != r[7])):
            print(
                '   ',
                who,
                '造兵',
                sum(x[2] * x[5] for r in q for x in r[6] if x[3] == 'u' and pick(r, x[0])) // 1000
                if False
                else [sum(x[i] for r in q for x in r[6] if x[3] == 'u' and pick(r, x[0])) for i in (4, 5)],
                '（造的、死的）',
            )
