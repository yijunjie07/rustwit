#!/usr/bin/env python3
"""测 cloud.py 遇到故障时会怎么做。用假的超算，不联网、不花核时，几秒钟。改了 cloud.py 就跑一遍：bench/cloud_test.py"""

import io, os, sys, tarfile, tempfile, threading, time

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cloud

real, begin, N = time.sleep, time.time(), 30


class Fast:  # 时间快 400 倍
    time = staticmethod(lambda: begin + (time.time() - begin) * 400)
    sleep = staticmethod(lambda x: real(x / 400))


def result():
    o = io.BytesIO()
    with tarfile.open(fileobj=o, mode='w:gz') as t:
        i = tarfile.TarInfo('out.txt')
        i.size = 2
        t.addfile(i, io.BytesIO(b'ok'))
    return o.getvalue()


class Fake:
    home, name, disk, h, q = '/h', '假', '', {}, staticmethod(str)

    def __init__(s, offline=0, broken=False, crowded=0):
        s.offline, s.broken, s.crowded = offline, broken, crowded  # 前几次传文件断网；作业一启动就挂；前几次名额被占满
        s.jobs, s.full, s.sent, s.early, s.posts, s.done, s.room = [], False, False, 0, 0, 0, 6
        s.mine, s.logs, s.cancels, s.old = set(), '/h/logs', 0, 0

    def mkdir(s, d):
        s.dirs = getattr(s, 'dirs', set()) | {d}

    def put(s, f, d, n):
        if s.offline > 0:
            s.offline -= 1
            raise RuntimeError('断网')
        s.sent |= n.startswith('now-')  # 挂牌是最后一步：挂了牌就是都传好了

    def ls(s, d):
        return [(f'{k:05d}.tgz', 1) for k in range(s.done)] if d.endswith('/done') else []

    def submit(s, n):
        s.posts += 1
        s.early += not s.sent
        s.full = s.crowded > 0
        if s.full:
            s.crowded -= 1
            return
        for _ in range(min(5, max(0, n))):
            s.old += 1
            s.jobs.append((str(s.old), 4))
            s.mine.add(str(s.old))
        if not s.broken:
            s.done = min(N, s.done + 8)

    states = lambda s: ['statC'] * len(s.jobs)
    get = lambda s, f: b'' if '/now-' in f else result()
    used = lambda s: 0
    busy = lambda s: ''

    def cancel(s):
        s.cancels += 1
        s.jobs = []


def main():
    cloud.JRE = __file__
    cloud.time, cloud.game = Fast, lambda: b'game'
    cloud.tree, cloud.web = lambda *a: [('x', b'x')], lambda *a, **k: {}
    cloud.LIMIT[0], cloud.START['假'] = 9e9, 0
    cloud.say = cloud.TALK = lambda *x: None
    bad = 0
    for what, how, want in (
        ('一切正常', {}, N),
        ('传文件断网 8 次', {'offline': 8}, N),
        ('名额先被占满 6 分钟', {'crowded': 6}, N),
        ('作业一启动就挂', {'broken': True}, 0),
    ):
        p = Fake(**how)
        cloud.ALL[:] = [p]
        B = [(0, ['java'], tempfile.mkdtemp(prefix='rw-fake-'), '/b', threading.Event()) for _ in range(N)]
        got = N - len(cloud.batch(B))
        for q in B:
            cloud.subprocess.run(['rm', '-rf', q[2]])
        ok = got == want and not p.early and (not p.broken or p.posts <= 2)
        bad += not ok
        print('✓' if ok else '✗', f'{what}：打完 {got}/{N} 局，交了 {p.posts} 次作业，文件没传好就交 {p.early} 次')
    # 接力：上一批留下 6 个作业，都到点收工了；不能当成“作业一启动就挂”，打完也不能取消还能接着用的作业
    p = Fake()
    p.jobs = [(f'旧{k}', 4) for k in range(6)]
    cloud.ALL[:] = [p]
    got = 0
    for _ in range(2):
        B = [(0, ['java'], tempfile.mkdtemp(prefix='rw-fake-'), '/b', threading.Event()) for _ in range(N)]
        p.done, p.sent = 0, False
        got += N - len(cloud.batch(B))
        for q in B:
            cloud.subprocess.run(['rm', '-rf', q[2]])
    homes = {d for d in p.dirs if d.endswith('/done')}  # 两批题一样，也不能用同一个文件夹
    ok = got == 2 * N and not p.cancels and not p.early and len(homes) == 2
    bad += not ok
    print(
        '✓' if ok else '✗',
        f'连着打两批，上一批的作业到点收工：打完 {got}/{2 * N} 局，中间取消了 {p.cancels} 次作业，用了 {len(homes)} 个文件夹',
    )
    sys.exit(bad)


if __name__ == '__main__':
    main()
