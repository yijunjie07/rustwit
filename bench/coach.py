#!/usr/bin/env python3
"""由外面的人（或 Claude）下场和她打。用法：bench/coach.py 目录 地图片段 种子 她的大脑 我用的大脑 对手.guess 小脑.net [我在哪边 0/1]
目录里出现 report-N.txt 就轮到我：写 order-N.txt，游戏才继续。"""

import sys, os, argparse, shutil

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import arena, grand

d, m, s, her, me, G, H = sys.argv[1:8]
side = int((sys.argv[8:] or [0])[0])
d = os.path.abspath(d)
shutil.rmtree(d, True)
os.makedirs(d)
her, me, G, H = map(os.path.abspath, (her, me, G, H))
m = [x for x in grand.names() if m in x][0]
a = argparse.Namespace(work=d + '/game', min=30, plan='', versus='')
os.makedirs(a.work)
a.extra = lambda _: (
    [f'-Drwbrain.guess={G}', '-Drwbrain.rows=true', '-Drwbrain.fields=true', f'-Drwbrain.coach.{side}={d}']
    + [f'-Drwbrain.mind.{t}=fixed' for t in (0, 1)]
    + [f'-Drwbrain.buy.{side}={me}', f'-Drwbrain.buy.{1 - side}={her}']
    + [f'-Drwbrain.micro.{t}={H}' for t in (0, 1)]
)
g = arena.play((m, int(s), side, 0, a))
open(d + '/结果.txt', 'w').write(
    f"{m} 我在{side}边：{ {'win': '我赢', 'loss': '她赢'}.get(g.get('result'), '平') } {g.get('minutes', 0):.1f} 分钟 出错 {g['error']}\n"
)
for x in os.listdir(g['dir'] + '/log'):
    shutil.copy(g['dir'] + '/log/' + x, d)
shutil.copy(g['dir'] + '/out.txt', d)
shutil.rmtree(a.work)
