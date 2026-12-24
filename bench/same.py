#!/usr/bin/env python3
"""改代码有没有改变她的行为：同样的种子重打一遍，过程必须和存下的标准答案完全一样。
用法：bench/same.py            检查
      bench/same.py --save     故意改了行为以后，重新存标准答案
比的是整局的单位位置、每次选择、每个单位的战绩和复盘文字，不只是输赢。约 1 分钟，不训练。"""

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import arena

ANSWERS = os.path.join(arena.P, 'bench', '标准答案.json')
BRAINS = os.path.join(arena.P, '大脑')
SCHOOL, MIND, HANDS, GUESS = (
    os.path.join(BRAINS, f) for f in ('买兵-第七期.buy', '新大脑-模仿.mind', '微操.net', '猜对手.guess')
)
MAPS = 'Beach,Big Is,Dire,Fire,Hills,Ice,Lake,Small,Two'.split(',')
TRICKS = 'raid=0.3,raidSize=4,feint=1,proxy=2,swap=0.8,bait=0.3'

# 名字: (0 号位, 1 号位, 原版难度)。每一方是 (买兵的大脑, 有没有微操, 随机度, 旋钮)；大脑 'rules' 是手写版，None 是原版
CASES = {
    'App 自学版 对 原版1.8倍': ((SCHOOL, True, '0.3', ''), None, 2),
    '手写版 对 原版1.4倍': (None, ('rules', False, '', ''), 1),
    '手写版全部招数 对 手写版': (('rules', False, '', TRICKS), ('rules', False, '', ''), 0),
    '新大脑 对 第七期加断矿': ((MIND, True, '0.3', ''), (SCHOOL, True, '1', 'raid=0.35,raidSize=5'), 0),
}


def options(sides):
    r = ['-Drwbrain.rows=true', '-Drwbrain.fields=true', f'-Drwbrain.guess={GUESS}']
    for team, side in enumerate(sides):
        r.append(f'-Drwbrain.mind.{team}=fixed')
        if side is None or side[0] == 'rules':
            continue
        brain, hands, heat, _ = side
        r += [f'-Drwbrain.buy.{team}={brain}', f'-Drwbrain.heat.{team}={heat}']
        if hands:
            r.append(f'-Drwbrain.micro.{team}={HANDS}')
    return r


def fingerprint(d):
    """整局的指纹：去掉耗时和文件名里的日期，其余都算"""
    out = open(d + '/out.txt', errors='replace').read()
    lines = [re.sub(r' ms=\d+', '', l) for l in out.split('\n') if l.startswith(('ARENA', 'STAT', 'BRAIN', 'WATCH'))]
    r = {'过程': hashlib.sha256('\n'.join(lines).encode()).hexdigest()[:16]}
    for f in sorted(os.listdir(d + '/log')):
        name = re.sub(r'^\d{4}-\d\d-\d\d_\d\d-\d\d-\d\d-', '', f)
        r[name] = hashlib.sha256(open(f'{d}/log/{f}', 'rb').read()).hexdigest()[:16]
    return r


def play(job):
    case, name, seed = job
    *sides, level = CASES[case]
    mine = 0 if sides[0] is not None else 1
    foe = sides[1 - mine]
    a = argparse.Namespace(work=tempfile.mkdtemp(prefix='rw-same-', dir='/tmp'), min=15, plan=sides[mine][3])
    a.versus = None if foe is None else foe[3]
    a.extra = lambda side: options(sides)
    g = arena.play((name, seed, mine, level, a))
    r = {'结果': g.get('result', '出错'), '出错': g['error'], '指纹': fingerprint(g['dir'])}
    shutil.rmtree(a.work, ignore_errors=True)
    return f'{case} | {name} | {seed}', r


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--save', action='store_true')
    ap.add_argument('--jobs', type=int, default=8)
    a = ap.parse_args()
    names = [
        m for m in sorted(os.listdir(arena.MAPS)) if m.startswith('[p2]') and m.endswith('.tmx') and any(q in m for q in MAPS)
    ]
    t = time.time()
    with ThreadPoolExecutor(a.jobs) as ex:
        now = dict(ex.map(play, [(c, m, 4100 + i) for c in CASES for i, m in enumerate(names)]))
    bad = [k for k, v in now.items() if v['出错']]
    print(f'{len(now)} 局，{time.time() - t:.0f} 秒，出错 {len(bad)}', *bad[:3])
    if a.save:
        json.dump(now, open(ANSWERS, 'w'), ensure_ascii=False, indent=1)
        print('已存成标准答案')
        return bool(bad)
    old = json.load(open(ANSWERS))
    differ = [k for k in {**old, **now} if old.get(k) != now.get(k)]
    for k in differ[:10]:
        x, y = old.get(k, {}).get('指纹', {}), now.get(k, {}).get('指纹', {})
        print('不一样：', k, '；不同的记录：', ' '.join(f for f in {**x, **y} if x.get(f) != y.get(f)))
    print(f'{len(old) - len(differ)}/{len(old)} 局和标准答案完全一样')
    return bool(differ or bad)


if __name__ == '__main__':
    sys.exit(main())
