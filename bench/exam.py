#!/usr/bin/env python3
"""用同一套考题考几个大脑（和训练时的考试一样）。用法：bench/exam.py 起点.mind 第七期.buy 对手.guess 小脑.net 大脑.mind ..."""

import sys, os

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import grand, arena

if __name__ == '__main__':
    s, r, g, h = map(os.path.abspath, sys.argv[1:5])
    arena.crew.start(int(os.environ.get('JOBS', 4)))
    more = [f'-Drwbrain.micro.{t}={h}' for t in (0, 1)]
    for f in sys.argv[5:]:
        grand.test(os.path.abspath(f), os.path.basename(f), s, r, g, more, lambda x: print(x, flush=True))
