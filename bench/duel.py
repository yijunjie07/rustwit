#!/usr/bin/env python3
"""两个大脑对打，或打原版。用法：bench/duel.py 对手.guess 种子数 起始种子 名字=大脑[+小脑.net] 名字=大脑[+小脑.net] [原版倍数 1 或 2：第二个改成原版]
每张双人图、每个种子都交换位置各打一局。大脑可以是 .buy 或 .mind。"""

import sys, os, re, collections, argparse, tempfile, shutil

sys.dont_write_bytecode = True
os.nice(5)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import arena, grand
from concurrent.futures import ThreadPoolExecutor


def cut(x):
    n, _, f = x.partition('=')
    f, _, h = f.partition('~')
    f, _, m = f.partition('+')
    return n, os.path.abspath(f), m and os.path.abspath(m), h  # 结尾 ~0.5：买东西时少一些随机


G = os.path.abspath(sys.argv[1])
K, S = int(sys.argv[2]), int(sys.argv[3])
A, B = cut(sys.argv[4]), cut(sys.argv[5])
LV = int((sys.argv[6:] or [0])[0])


def go(j):
    m, s, side = j
    who = {side: A} if LV else {side: A, 1 - side: B}
    a = argparse.Namespace(work=tempfile.mkdtemp(prefix='rws-', dir='/tmp'), min=25, plan='', versus=None if LV else '')
    a.extra = lambda _: (
        [f'-Drwbrain.guess={G}', '-Drwbrain.fields=true', '-Drwbrain.rows=true']
        + [f'-Drwbrain.mind.{t}=fixed' for t in (0, 1)]
        + [f'-Drwbrain.buy.{t}={w[1]}' for t, w in who.items()]
        + [f'-Drwbrain.micro.{t}={w[2]}' for t, w in who.items() if w[2]]
        + [f'-Drwbrain.heat.{t}={w[3]}' for t, w in who.items() if w[3]]
    )
    g = arena.play((m, s, side, LV, a))
    o = open(g['dir'] + '/out.txt', errors='replace').read()
    shutil.rmtree(a.work)
    if g['error']:
        print('!! 出错', m, s, o[max(0, o.find('BRAIN ERROR')) :][:300], flush=True)
    return g.get('result'), bool(g['error']), [float(x) for x in re.findall(r'^MIND ([\d.]+) ms', o, re.M)], m


with ThreadPoolExecutor(int(os.environ.get('JOBS', 6))) as ex:
    R = list(ex.map(go, [(m, s, side) for s in range(S, S + K) for m in grand.names() for side in (0, 1)]))
c = collections.Counter(r[0] for r in R)
w, l = c['win'], c['loss']
lo, hi = arena.wilson(w, max(1, w + l))
q = [x for r in R for x in r[2]]
print(
    f"{A[0]} 对 {'原版%s倍' % ['', '1.4', '1.8'][LV] if LV else B[0]}：{w}胜{l}负{c['draw']}平，赢 {100 * w / max(1, w + l):.0f}%（{100 * lo:.0f}–{100 * hi:.0f}），出错 {sum(r[1] for r in R)}"
    + (f"，想一次 {sum(q) / len(q):.1f} 毫秒" if q else '')
)
