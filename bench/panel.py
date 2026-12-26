#!/usr/bin/env python3
"""考官团：一个打法要和十来种不同风格的对手都打，才算真的强。只打赢“原来的她”，可能只是更会打她。
用法：RW_BUILD=…/build bench/panel.py 目录 --who 打法册.npz --atlas 地图目录 --first 500000 --seeds 6 [--only 名字,名字] [--foes 考官,考官] [--cloud inf]
打法册：名字 → 一个点；“名字|图|出生点” → 只在那里用的点（看地图选打法）。不在册子里的名字“她”= 原来的她
每局都存，断了用同一条命令接着打；考过的不重打"""

import argparse, collections, json, os, shutil, sys, tempfile, threading, time

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np

import arena, atlas, cloud, general, records, whims

LEAD = general.B + '指挥-模仿.mind'
MINUTES = 25  # 一局最多打几分钟，到时间算平局
RUSH = 'factoryAt=1,factory2At=3,firstWave=1200,waveStep=500,light=9,factoryUpgrade=4'
# 考官：买兵的大脑（空 = 手写）、有没有学出来的指挥、手写的数字、性子；写成数字 = 原版 AI 的难度
FOES = {
    '原来的她': (general.BRAIN, True, '', None),
    'App 版': (general.BRAIN, False, '', None),
    '第七期': (general.B + '买兵-第七期.buy', False, '', None),
    '手写默认': ('', False, '', None),
    '手写快攻': ('', False, RUSH, None),
    '手写断矿': ('', False, 'raid=0.25,raidSize=4,light=6', None),
    '340 改': (general.BRAIN, True, '', '340全'),
    '374 改': (general.BRAIN, True, '', '374走'),
    '强10': (general.BRAIN, True, 'wing=1045,wingRisk=0.3842', '强10'),  # 第一代强点（2026-12-26）
    '原版1倍': 0,
    '原版1.4倍': 1,
    '原版1.8倍': 2,
    '原版3.7倍': 3,
}
TEMPERS = general.B + '考官性子.npz'
# 以后每一代最强的她都冻结成考官：名字 → 她用的全部参数（bench/panel.py --keep 名字=打法册里的名字 存进来的）
KEPT = general.B + '考官册.json'
if os.path.exists(KEPT):
    FOES.update({k: tuple(v) for k, v in json.load(open(KEPT)).items()})


def seat(t, buy, lead, extra):
    """坐在 t 号位的一方要的游戏参数"""
    x = [f'-Drwbrain.mind.{t}=fixed']
    if buy:
        x += [f'-Drwbrain.buy.{t}={buy}', f'-Drwbrain.heat.{t}=0.3', f'-Drwbrain.micro.{t}={general.HANDS}']
    if lead:
        x += [f'-Drwbrain.general.{t}={LEAD}', f'-Drwbrain.calm.{t}=0.3']
    return x + extra


def foe(name, t, wild):
    """考官坐在 t 号位"""
    buy, lead, genes, temper = FOES[name]
    if isinstance(temper, list):
        return seat(t, general.BRAIN, lead, [f'-Drwbrain.{k}.{t}={v}' for k, v in temper]), genes
    x = []
    if temper:
        v = [f'{q:.4g}' for q in np.round(wild[temper], 2)]
        x = [f'-Drwbrain.whim.{t}=' + ','.join(v[:123]), f'-Drwbrain.urge.{t}=' + ','.join(v[123:])]
    return seat(t, buy, lead, x), genes


def play(j):
    m, seed, t, (mine, genes), (theirs, other), level = j
    a = argparse.Namespace(work=tempfile.mkdtemp(prefix='rwp-', dir='/tmp'), min=MINUTES, plan=genes, versus=other)
    a.extra = lambda _: (
        ['-Drwbrain.rows=true', '-Drwbrain.early=4', f'-Drwbrain.guess={general.GUESS}', '-Drwbrain.hold=8'] + mine + theirs
    )
    try:
        g = arena.play((m, seed, t, level, a))
        d = f'{g["dir"]}/log/team{t}'
        return dict(
            error=g['error'],
            score={'win': 1.0, 'loss': 0.0}.get(g.get('result'), 0.5),
            minutes=round(g.get('minutes', 0), 1),
            rich=g['rich'] if 'rich' in g else arena.rich(g.get('stat', [])),
            me=whims.style(records.rows(d + '.rows.csv')),
            go=whims.march(d + '.orders'),
        )
    finally:
        shutil.rmtree(a.work, ignore_errors=True)


def keep(name, M, z):
    """把一个打法冻结成考官"""
    q = json.load(open(KEPT)) if os.path.exists(KEPT) else {}
    q[name] = ['', True, M.genes(z), [o[len('-Drwbrain.') :].split('.0=', 1) for o in M.options(0, [z])]]
    with open(KEPT, 'w') as f:
        json.dump(q, f, ensure_ascii=False, indent=0)


def exam(out, M, book, who, foes, first, seeds, jobs, extra='', maps=None, seats=(0, 1), opt=''):
    """返回 {(名字, 考官, 图, 种子, 出生点): 得分}"""
    os.makedirs(out, exist_ok=True)
    hold, box, mu, R = atlas.lock(out), out + '/对局.jsonl', threading.Lock(), {}
    if os.path.exists(box):
        for l in open(box):
            if l.endswith('\n'):
                q = json.loads(l)
                R[tuple(q['key'])] = q['score']
    wild = np.load(TEMPERS)

    def one(k):
        w, f, m, s, t = k
        z = book.get(f'{w}|{m}|{t}', book.get(w)) if w != '她' else M.zero()
        mine = seat(t, general.BRAIN, True, M.options(t, [z])), M.genes(z) + (f',{extra}' if extra and w != '她' else '')
        if opt and w != '她':
            mine = mine[0] + [f'-Drwbrain.{v.replace("=", f".{t}=")}' for v in opt.split(',')], mine[1]
        van = isinstance(FOES[f], int)
        g = play((m, s, t, mine, ([], None) if van else foe(f, 1 - t, wild), FOES[f] if van else 0))
        if g.pop('error'):
            return
        with mu, open(box, 'a') as o:
            o.write(json.dumps(dict(key=k, **g), ensure_ascii=False) + '\n')
            R[k] = g['score']

    J = [
        (w, f, m, s, t)
        for s in range(first, first + seeds)
        for m in maps or arena.names()
        for f in foes
        for w in who
        for t in seats
    ]
    todo = [k for k in J if k not in R]
    for k in range(0, len(todo), 1800):
        general.many(todo[k : k + 1800], jobs, one)
    del hold
    return {k: R[k] for k in J if k in R}


def tell(R, base='她'):
    """每个打法对每个考官的得分，和同题下比“她”好多少"""
    T, foes, who = collections.defaultdict(dict), list(dict.fromkeys(k[1] for k in R)), list(dict.fromkeys(k[0] for k in R))
    for (w, f, *q), v in R.items():
        T[w, f][tuple(q)] = v
    pm = lambda v: f'{100 * np.mean(v):5.1f} ±{196 * np.std(v) / max(1, len(v)) ** 0.5:4.1f}'
    L = ['考官        ' + '  '.join(f'{w:<14}' for w in who)]
    for f in foes:
        L.append(f'{f:<8}' + '  '.join(f'{pm(list(T[w, f].values())):<14}' for w in who))
    # 总分：每个考官一样重；误差也按考官分开算
    mean = lambda w: np.mean([np.mean(list(T[w, f].values())) for f in foes])
    err = lambda w: 196 * np.sqrt(np.sum([np.var(list(T[w, f].values())) / len(T[w, f]) for f in foes])) / len(foes)
    L.append('平均      ' + '  '.join(f'{100 * mean(w):5.1f} ±{err(w):4.1f}  ' for w in who))
    L.append('最差的一个  ' + '  '.join(f'{100 * min(np.mean(list(T[w, f].values())) for f in foes):5.1f}       ' for w in who))
    for w in who:
        if w != base and base in who:
            d = [[v - T[base, f][q] for q, v in T[w, f].items() if q in T[base, f]] for f in foes]
            e = 196 * np.sqrt(np.sum([np.var(x) / len(x) for x in d])) / len(foes)
            L.append(
                f'{w} 比“{base}”平均 {100 * np.mean([np.mean(x) for x in d]):+.1f} ±{e:.1f}（每个考官 {len(d[0])} 局，同题比）'
            )
    return L


def main():
    p = argparse.ArgumentParser()
    p.add_argument('out')
    p.add_argument('--who', required=True)
    p.add_argument('--atlas', required=True)
    p.add_argument('--only')
    p.add_argument('--foes', default=','.join(FOES))
    p.add_argument('--first', type=int, default=500000)
    p.add_argument('--seeds', type=int, default=6)
    p.add_argument('--extra', default='', help='打法册里的打法都另加的数字，例如 mop=1')
    p.add_argument('--opt', default='', help='打法册里的打法都另加的开关，例如 omni=true（只给考试用的作弊）')
    p.add_argument('--keep', help='名字=打法册里的名字：不考试，把这个打法冻结成考官')
    p.add_argument('--map', default='', help='只考名字里有这几个字的图')
    p.add_argument('--seat', type=int, help='只坐这个出生点')
    p.add_argument('--jobs', type=int, default=4)
    p.add_argument('--cloud', type=float, default=0)
    a = p.parse_args()
    z = np.load(a.who)
    book = {k: z[k] for k in z.files}
    if a.keep:
        name, z = a.keep.split('=')
        return keep(name, atlas.Map(a.atlas), book[z])
    who = a.only.split(',') if a.only else ['她'] + [k for k in dict.fromkeys(q.split('|')[0] for q in book) if k != '她']
    if a.cloud:
        cloud.SKIP += ['*.buys', '*.fields', '*.grounds', '*.done.csv', '*deeds.csv']
        cloud.start(a.cloud)
    t0 = time.time()
    maps, seats = [m for m in arena.names() if a.map in m], (0, 1) if a.seat is None else (a.seat,)
    L = tell(exam(a.out, atlas.Map(a.atlas), book, who, a.foes.split(','), a.first, a.seeds, a.jobs, a.extra, maps, seats, a.opt))
    with open(a.out + '/结果.txt', 'a') as f:
        for x in L:
            print(x, file=f)
            print(x, flush=True)
    print(f'{time.time() - t0:.0f} 秒', flush=True)


if __name__ == '__main__':
    main()
