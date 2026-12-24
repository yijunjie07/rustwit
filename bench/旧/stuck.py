#!/usr/bin/env python3
"""看没赢的对局卡在哪：bench/stuck.py <arena.py --keep 的目录>"""

import glob, json, re, sys

d = sys.argv[1]
for g in json.load(open(d + '/results.json')):
    if g.get('result') == 'win':
        continue
    k = re.sub(r'\W', '', g['map'])[:24] + f"-{g['seed']}-{g['side']}-{g['level']}"
    print('##', k, g.get('result'), round(g.get('minutes', 0)))
    f = glob.glob(f'{d}/{k}/**/*.jsonl', recursive=True)
    L = [r for r in map(json.loads, open(f[0])) if 'own' in r] if f else []
    for r in L[24 :: max(1, len(L) // 5)]:
        o = r['own']
        print(
            ' ',
            r['t'],
            '$',
            r['money'],
            r['goal'],
            r['state'],
            r['target'],
            '战力',
            r['power'],
            '见',
            r['seenPower'],
            '威胁',
            r['threat'],
            {a: b for a, b in o.items() if 'Turret' not in a},
            '| 敌',
            r['seen'],
        )
    print('  剩余敌人', {n: b - x for t, n, c, kk, b, x in g.get('stat', []) if t != g['side'] and b > x})
