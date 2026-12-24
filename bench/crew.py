"""让局域网里别的电脑帮忙打练习局。帮手双击桌面脚本就会来领局，窗口开着就帮忙，关掉就停；没打完的局会转给别人重打。
来往都用脚本里的暗号验真（暗号本身不上网线），帮手只会运行这里签过名的局。"""

import http.server, threading, queue, hmac, hashlib, json, zipfile, io, os, re, time, secrets, subprocess, urllib.parse

P = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
C = P + '/crew'
PORT = 8765
SLOTS, SEEN, JOBS, BLOB, COUNT = queue.Queue(), {}, {}, {}, {}
LOCK = threading.Lock()
SHARE = 0.4  # 每个帮手最多用它报上来的空位的四成：一局约占 1.5 个核心，这样大约用六成 CPU
HAVE, REST, MOST = {}, {}, {}  # 每个帮手：在等或在打的空位、正在歇着的空位数、一共见过多少空位
ON = False
CACHE = {}


def token():
    f = C + '/token'
    if not os.path.exists(f):
        os.makedirs(C, exist_ok=True)
        fd = os.open(f, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        os.write(fd, secrets.token_hex(24).encode())
        os.close(fd)
    return open(f).read().strip()


sha = lambda b: hashlib.sha256(b).hexdigest()


def sign(*a):
    return hmac.new(KEY, '\n'.join(a).encode(), hashlib.sha256).hexdigest()


def blob(b):
    h = sha(b)
    BLOB[h] = b
    return h


def pack(root, keep=lambda n: True):
    """文件夹打成 zip；内容一样，指纹就一样"""
    z = io.BytesIO()
    o = zipfile.ZipFile(z, 'w', zipfile.ZIP_DEFLATED)
    for r, ds, fs in os.walk(root):
        ds.sort()
        for x in sorted(fs):
            n = os.path.relpath(os.path.join(r, x), root)
            if keep(n):
                i = zipfile.ZipInfo(n)
                i.compress_type = zipfile.ZIP_DEFLATED
                o.writestr(i, open(os.path.join(r, x), 'rb').read())
    o.close()
    return blob(z.getvalue())


class Slot:
    """一个能打一局的空位。who 是空的就是本机"""

    def __init__(s, who=None):
        s.who, s.job, s.gone, s.ready, s.done, s.data = who, None, False, threading.Event(), threading.Event(), None

    def give(s, job):
        with LOCK:
            if s.gone:
                return False
            s.job = job
            JOBS[job['id']] = s
            s.ready.set()
            return True


def free(s):
    """帮手的这个空位用完了（要先拿到 LOCK）"""
    HAVE.get(s.who, set()).discard(s)


def closed():
    """crew/帮手到几点 里写着时间（秒）：过了就不再派局；再过 12 小时自动作废，免得挡住以后的训练"""
    try:
        return 0 < time.time() - float(open(C + '/帮手到几点').read()) < 12 * 3600
    except (OSError, ValueError):
        return False


def ask(who):
    """帮手来要局：没到四成就给它一个空位，到了就先歇着"""
    with LOCK:
        have = HAVE.setdefault(who, set())
        MOST[who] = max(MOST.get(who, 0), len(have) + REST.get(who, 0) + 1)
        if closed() or len(have) >= max(1, int(MOST[who] * SHARE)):
            REST[who] = REST.get(who, 0) + 1
            return None
        q = Slot(who)
        have.add(q)
        return q


def order(cmd, d, build):
    """把本机的命令写成哪台电脑都能用的样子：路径换成代号，用到的权重文件按指纹去领"""
    key = ('build', build)
    if key not in CACHE:
        CACHE[key] = pack(build, lambda n: n == 'rw-brain-agent.jar' or n.startswith('arena/'))
    if 'game' not in CACHE:
        CACHE['game'] = pack(P + '/.game', lambda n: not n.endswith(('.dylib', '.DS_Store', '.sh')) and not n.startswith('font/'))
    a, files = [], []
    for x in cmd[1:]:
        k, e, v = x.partition('=')
        if e and v.startswith('/') and os.path.isfile(v):
            q = ('file', v, os.path.getmtime(v))
            if q not in CACHE:
                CACHE[q] = blob(open(v, 'rb').read())
            files.append(CACHE[q])
            x = f'{k}=' + '{F}' + CACHE[q]
        if x == f'{build}/arena:game-lib.jar:libs/*':
            x = '{B}/arena{;}game-lib.jar{;}libs/*'
        a.append(x.replace(d, '{D}').replace(build, '{B}'))
    return dict(id=secrets.token_hex(8), game=CACHE['game'], build=CACHE[key], files=files, args=a)


TRUST = {}  # 每个帮手：连着弄丢了几局、歇到什么时候


def here(cmd, d, s):
    try:
        with open(d + '/out.txt', 'w') as f:
            try:
                subprocess.run(cmd, cwd=d, stdout=f, stderr=subprocess.STDOUT, timeout=300)
            except subprocess.TimeoutExpired:
                f.write('\nTIMEOUT\n')
    finally:
        SLOTS.put(s)
    COUNT['本机'] = COUNT.get('本机', 0) + 1


def spare():
    """本机有没有闲着的空位。有空位闲着，说明已经没有别的局在排队了"""
    for _ in range(SLOTS.qsize()):
        try:
            s = SLOTS.get_nowait()
        except queue.Empty:
            return None
        if s.who is None:
            return s
        SLOTS.put(s)


def run(cmd, d, build):
    """打一局，谁有空位谁打。帮手断线、超时或者交回来的不完整，就换个空位重来"""
    job = None
    while True:
        s = SLOTS.get()
        if s.who is None:
            return here(cmd, d, s)
        with LOCK:
            job = job or order(cmd, d, build)
            job = dict(job, id=secrets.token_hex(8))
        if not s.give(job):
            continue
        t = time.time()
        mine = None
        while not s.done.wait(1) and time.time() - SEEN.get(s.who, 0) < 25 and time.time() - t < 180:
            if time.time() - t > 20:  # 收尾时不干等帮手：本机闲着就自己打
                mine = spare()
                if mine:
                    break
        with LOCK:
            JOBS.pop(job['id'], None)
            free(s)
        if s.data and unpack(s.data, d):
            if mine:
                SLOTS.put(mine)
            TRUST.pop(s.who, None)
            COUNT[s.who] = COUNT.get(s.who, 0) + 1
            return
        with LOCK:
            n = TRUST.get(s.who, (0, 0))[0] + 1
            TRUST[s.who] = (n, time.time() + min(120, 15 * (n - 2)) if n > 2 else 0)  # 老弄丢就先歇一会儿
        if mine:
            COUNT['接手'] = COUNT.get('接手', 0) + 1
            return here(cmd, d, mine)
        COUNT['重打'] = COUNT.get('重打', 0) + 1


def unpack(b, d):
    try:
        z = zipfile.ZipFile(io.BytesIO(b))
        os.makedirs(d + '/log', exist_ok=True)
        ok = False
        for i in z.infolist():
            if not re.fullmatch(r'out\.txt|log/[\w.\-]+', i.filename) or i.file_size > 64 << 20:
                return False
            x = z.read(i)
            x = x if i.filename.endswith(('.buys', '.fields')) else x.replace(b'\r\n', b'\n')
            ok |= i.filename == 'out.txt' and b'ARENA winner=' in x
            open(os.path.join(d, i.filename), 'wb').write(x)
        return ok
    except (zipfile.BadZipFile, OSError):
        return False


class Web(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(s, *a):
        pass

    def send(s, code, b=b'', sig=''):
        s.send_response(code)
        s.send_header('Content-Length', str(len(b)))
        s.send_header('X-Sig', sign('reply', sig, sha(b)))
        s.end_headers()
        try:
            s.wfile.write(b)
            return True
        except OSError:
            return False

    def handle_one_request(s):
        try:
            super().handle_one_request()
        except OSError:
            s.close_connection = True

    def do_GET(s):  # Java 和帮手程序不是秘密，脚本里记着它们的指纹
        n = s.path[6:] if s.path.startswith('/file/') else ''
        if n in ('worker.jar', 'jre-mac.tar.gz', 'jre-win.zip') and os.path.exists(f'{C}/{n}'):
            s.send(200, open(f'{C}/{n}', 'rb').read())
        else:
            s.send(404)

    def do_POST(s):
        n = int(s.headers.get('Content-Length') or 0)
        if n > 64 << 20:
            return s.send(413)
        b = s.rfile.read(n)
        who, when, sig = (s.headers.get(k) or '' for k in ('X-Who', 'X-Time', 'X-Sig'))
        if not hmac.compare_digest(sig, sign(s.path, who, when, sha(b))):
            return s.send(403)
        if not when.isdigit():
            return s.send(403)
        SEEN[who] = time.time()
        at = s.path.split('/')
        if at[1] == 'beat':
            return s.send(200, b'', sig)
        if at[1] == 'blob':
            return s.send(200, BLOB[at[2]], sig) if at[2] in BLOB else s.send(404, b'', sig)
        if at[1] == 'done':
            with LOCK:
                q = JOBS.get(at[2])
            if q and q.who == who:
                q.data = b
                q.done.set()
            return s.send(200, b'', sig)
        if at[1] == 'take':
            if TRUST.get(who, (0, 0))[1] > time.time():
                time.sleep(10)
                return s.send(204, b'', sig)
            q = ask(who)
            if q is None:
                time.sleep(10)
                with LOCK:
                    REST[who] -= 1
                return s.send(204, b'', sig)
            SLOTS.put(q)
            q.ready.wait(15)
            with LOCK:
                q.gone = q.job is None
                if q.gone:
                    free(q)
            if q.gone:
                return s.send(204, b'', sig)
            if not s.send(200, json.dumps(q.job).encode(), sig):
                q.done.set()  # 没送到，马上换人
            return
        s.send(404, b'', sig)


KEY = b''


def start(jobs):
    """本机同时打 jobs 局，再加上所有来帮忙的电脑"""
    global ON, KEY
    with LOCK:
        if ON:
            return
        ON = True
        KEY = token().encode()
    for _ in range(jobs):
        SLOTS.put(Slot())
    try:
        w = http.server.ThreadingHTTPServer(('0.0.0.0', PORT), Web)
        w.daemon_threads = True
        threading.Thread(target=w.serve_forever, daemon=True).start()
    except OSError:
        print('另一个训练正在用帮手，这个只用本机')


def helped():
    return '，'.join(f"{'帮手' + k[:4] if k not in ('本机', '重打', '接手') else k} {v} 局" for k, v in COUNT.items())
