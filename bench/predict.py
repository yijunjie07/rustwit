#!/usr/bin/env python3
"""第一把尺子：她有多好猜？一个看过她很多局的“老对手”，在同一张图、同一个出生点，能不能猜中她这局的样子。
不用训练：拿她别的局当经验。三样都是越低越难猜：
  开局重样：第 3 分钟的（矿数、陆军厂、空海厂）和她别的局里最常见的那种一样的机会
  中期猜中：前 3 分钟的样子最像的那几局，6 到 10 分钟的家底和走法，能解释这一局多少（0 = 完全猜不到，1 = 全中）
  花样：同一个局面下，她的局分成几种明显不同的样子（有效种类数）
用法：bench/predict.py 名字=对局.jsonl[:打法名] …    对局文件里每行要有 key 或 map/seat，和 me、go"""

import collections, json, sys

import numpy as np


def load(spec):
    """一批局：[(图, 出生点, 家底 3×13, 走法 43)]"""
    f, _, who = spec.partition(':')
    r = []
    for l in open(f):
        if not l.endswith('\n'):
            continue
        q = json.loads(l)
        if 'key' in q:
            w, foe, m, _, t = q['key']
            if (not who or w == who) and q['me'] and q['go']:
                r.append((m, t, np.array(q['me']).reshape(3, 13), np.array(q['go'])))
    return r


def repeat(R):
    """开局重样"""
    G = collections.defaultdict(list)
    for m, t, me, _ in R:
        G[m, t].append((int(me[0, 1:4].sum()), int(me[0, 5]), int(me[0, 6] + me[0, 7])))
    n = [(collections.Counter(v).most_common(1)[0][1] - 1) / (len(v) - 1) for v in G.values() if len(v) > 3]
    return 100 * np.mean(n)


def shape(R):
    """中期猜中、花样"""
    late = np.array([np.r_[me[1:].ravel(), go[14:42]] for _, _, me, go in R])
    early = np.array([np.r_[me[0], go[:14]] for _, _, me, go in R])
    where = np.array([hash((m, t)) for m, t, _, _ in R])
    for A in (late, early):  # 减去图和出生点的平均
        for w in set(where):
            A[where == w] -= A[where == w].mean(0)
    return late, early, where


def main():
    S = {q.partition('=')[0]: load(q.partition('=')[2]) for q in sys.argv[1:]}
    sd = np.sqrt(np.mean([shape(R)[0].var(0) for R in S.values()], 0)) + 1e-3  # 大家用同一把尺子
    se = np.sqrt(np.mean([shape(R)[1].var(0) for R in S.values()], 0)) + 1e-3
    for name, R in S.items():
        late, early, where = shape(R)
        late, early = late / sd, early / se
        d = ((early[:, None] - early[None]) ** 2).sum(2) + 1e9 * (where[:, None] != where[None]) + 1e12 * np.eye(len(R))
        near = np.argsort(d, 1)[:, :5]
        ok = np.take_along_axis(d, near, 1).max(1) < 1e9
        hit = 1 - ((late - late[near].mean(1)) ** 2)[ok].sum() / (late[ok] ** 2).sum()
        cov = np.cov(late.T)
        e = np.linalg.eigvalsh(cov)
        print(
            f'{name}：{len(R)} 局；开局重样 {repeat(R):.0f}%；中期猜中 {hit:.2f}；同一局面下的波动 {np.sqrt((late**2).mean()):.2f}；花样（有效方向数）{e.sum() ** 2 / (e**2).sum():.1f}'
        )


if __name__ == '__main__':
    main()
