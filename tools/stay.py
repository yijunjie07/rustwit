#!/usr/bin/env python3
"""长实验不怕断线：实验在自己的会话里跑，连接断了它照常跑；再运行同一条命令，就只是接着等它，不会开出第二份。
用法：tools/stay.py 记录文件夹 命令 参数…    输出接在 文件夹/过程.txt 后面；退出码和命令的一样。要停：tools/stay.py 文件夹 --stop"""

import json, os, signal, subprocess, sys, time


def alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def main():
    box, cmd = sys.argv[1], sys.argv[2:]
    os.makedirs(box, exist_ok=True)
    note = box + '/在跑.json'
    old = json.load(open(note)) if os.path.exists(note) else {}
    if cmd == ['--stop']:
        if old.get('pid') and alive(old['pid']):
            os.killpg(old['pid'], signal.SIGTERM)
        return 0
    if old.get('cmd') != cmd or 'code' in old or not alive(old.get('pid', 0) or 2**22):
        out = open(box + '/过程.txt', 'a')
        # 中间隔一个小程序，专门记下退出码：我们不在的时候它也在
        keep = (
            'import json,subprocess,sys;r=subprocess.call(sys.argv[2:]);n=json.load(open(sys.argv[1]));n["code"]=r;'
            'json.dump(n,open(sys.argv[1],"w"),ensure_ascii=False)'
        )
        p = subprocess.Popen(
            ['/usr/bin/caffeinate', '-i', sys.executable, '-c', keep, note, *cmd],
            stdin=subprocess.DEVNULL,
            stdout=out,
            stderr=out,
            start_new_session=True,
            env={**os.environ, 'RW_STAY': '1'},
        )
        json.dump(dict(pid=p.pid, cmd=cmd, at=time.strftime('%m-%d %H:%M')), open(note, 'w'), ensure_ascii=False)
    while True:
        time.sleep(2)
        n = json.load(open(note)) if os.path.getsize(note) else {}
        if 'code' in n:
            return n['code'] & 255
        if n.get('pid') and not alive(n['pid']):
            time.sleep(1)
            n = json.load(open(note))
            return n.get('code', 1) & 255


if __name__ == '__main__':
    sys.exit(main())
