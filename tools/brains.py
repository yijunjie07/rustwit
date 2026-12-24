#!/usr/bin/env python3
"""把 build/ 里的大脑打包成 App 能安装的样子：我们自己的代码 + 一份只含新增字节的补丁。不带任何游戏代码。
用法：tools/brains.py 编号 名字 [--order 0] [--prop k=v …] [--file 权重文件 …]"""

import argparse, hashlib, json, os, shutil, struct, subprocess, sys, tempfile, zipfile

P = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JAVA = os.environ.get('JAVA_BIN', '/opt/homebrew/opt/openjdk/bin') + '/java'
ap = argparse.ArgumentParser()
ap.add_argument('id')
ap.add_argument('name')
ap.add_argument('--order', type=int, default=0)
ap.add_argument('--prop', action='append', default=[])
ap.add_argument('--file', action='append', default=[])
A = ap.parse_args()


def diff(a, b, n=12):
    at = {}
    [at.setdefault(a[i : i + n], i) for i in range(len(a) - n)]
    out, add, i, hint = [], bytearray(), 0, 0

    def flush():
        if add:
            out.append(b'A' + struct.pack('<I', len(add)) + bytes(add))
            add.clear()

    while i < len(b):
        c = hint if a[hint : hint + n] == b[i : i + n] and len(b) - i >= n else at.get(b[i : i + n], -1)
        if c < 0:
            add.append(b[i])
            i += 1
            hint += 1
            continue
        m = n
        while c + m < len(a) and i + m < len(b) and a[c + m] == b[i + m]:
            m += 1
        flush()
        out.append(b'C' + struct.pack('<II', c, m))
        i += m
        hint = c + m
    flush()
    return b''.join(out)


t = tempfile.mkdtemp()
subprocess.run([JAVA, '-cp', P + '/build/rw-brain-agent.jar', 'rwbrain.agent.Agent', P + '/.game/game-lib.jar', t], check=True)
old, new = open(t + '/old.class', 'rb').read(), open(t + '/new.class', 'rb').read()
shutil.rmtree(t)
d = f'{P}/app/brains/{A.id}'
shutil.rmtree(d, ignore_errors=True)
os.makedirs(d)
p = diff(old, new)
open(d + '/ai.patch', 'wb').write(p)
with zipfile.ZipFile(P + '/build/rw-brain-agent.jar') as z, zipfile.ZipFile(d + '/brain.jar', 'w', zipfile.ZIP_DEFLATED) as o:
    for n in sorted(z.namelist()):
        if n.startswith('rwbrain/') and not n.endswith('/') and not n.startswith('rwbrain/agent/Agent'):
            o.writestr(zipfile.ZipInfo(n, (2025, 1, 1, 0, 0, 0)), z.read(n), zipfile.ZIP_DEFLATED)
for f in A.file:
    shutil.copy(f, d)
sha = lambda b: hashlib.sha256(b).hexdigest()
json.dump(
    {
        'name': A.name,
        'order': A.order,
        'props': dict(x.split('=', 1) for x in A.prop),
        'files': [os.path.basename(f) for f in A.file],
        'class': 'com/corrodinggames/rts/game/a/a.class',
        'class_sha256': sha(old),
        'patched_sha256': sha(new),
    },
    open(d + '/brain.json', 'w'),
    ensure_ascii=False,
    indent=1,
)
print(
    f'{A.id}：原类 {len(old)} 字节，补丁 {len(p)} 字节，其中新增内容 {len(p) - 9 * p.count(b"C")} 字节左右；大脑 {os.path.getsize(d + "/brain.jar")} 字节'
)
