"""超算互联网（SCNet）帮忙打局：昆山从头打，西南从尾打，华中从中间打，碰头就停；每打完一局就传回来。
用法：在脚本里 cloud.start(上限核时)，之后 arena.play 的对局都送到超算上。密钥只从 AK_SK_*.xlsx 里读，不存、不显示。"""

import atexit, glob, gzip, hashlib, hmac, io, json, os, re, signal, socket, subprocess, sys, tarfile, threading, time, zipfile
import http.client, urllib.error, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor

import crew

P = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JRE = P + '/crew/jre-linux.tar.gz'
JRE_SUM = '9e15835ca3451a0089aac2c3667c009bc2743b9cb15030a14c6f5ec05f8d5aaf'
# 区域、队列、每个作业几个核（小的先交，容易排上；有几个核就同时打几局）、从哪头打。上限：昆山、华中各 128 核，西南 320 核，每边 20 个作业
PLACES = [
    ('昆山', 'kshdtest01', [4] * 4 + [16] * 7, 'up'),
    ('西南', 'cdhctest', [4] * 4 + [16] * 16, 'down'),
    ('华中', 'hx1hdtest', [4] * 4 + [16] * 7, 'mid'),
]
LIFE = {}  # 某种核数的作业接活接到第几秒；没写的都按 LONG
LONG = 420  # 申请 10 分钟，容易插进空档。试过 16 核申请 30 分钟（2026-12-26 凌晨）：排队太久，反而更慢
SKIP = ['2*-team*', '*.sight.csv']  # 不用传回来的记录
WEB = 'https://www.scnet.cn/ac/openapi/v2/center'


def say(*x):
    """屏幕没人看了（连接断了）也接着干活"""
    try:
        print(*x, flush=True)
    except OSError:
        sys.stdout = open(os.devnull, 'w')


WORK = r'''#!/bin/bash
# relay.sh 同时几局 up|down|mid 哪条道 接活到第几秒：打完一批直接接下一批，不用重新排队。now-道 里写着现在打哪一批
export O=$2 LIFE=$4 H=$(cd "$(dirname "$0")" && pwd) W=$(mktemp -d /tmp/rw.XXXXXX); trap 'rm -rf $W' EXIT
mkdir $W/jre $W/f; tar xzmf $H/jre.tgz -C $W/jre --strip-components=1
take() { # 接新的一批；还是老的那批、或者没传好，就不接
  local t n; read -r t n 2>/dev/null < $H/now-$1 || return 1
  [[ "$t $n" =~ ^r-[0-9a-f]{16}\ [0-9]+$ ]] && [ "$t $n" != "$SEEN" ] && [ -d $H/$t/claim-$n ] && [ -s $H/$t/need.sh ] || return 1
  export R=$H/$t K=$H/$t/claim-$n; . $R/need.sh
  if [ "$GAME $BUILD" != "$HAVE" ]; then
    rm -rf $W/game $W/build; HAVE=; tar xzmf $H/$GAME -C $W && tar xzmf $H/$BUILD -C $W || return 1; HAVE="$GAME $BUILD"
  fi
  rm -rf $W/jobs; tar xzmf $R/jobs.tgz -C $W || return 1
  for x in $FILES; do [ -e $W/f/$x ] || { cp $H/f-$x $W/f/.$x && mv $W/f/.$x $W/f/$x; } || return 1; done
  export N=$(ls $W/jobs | wc -l); [ $N -gt 0 ] && SEEN="$t $n"
}
next() { # 领下一局：领过的总是连着的；以前打完的、别的区域打完的都跳过
  [ $SECONDS -gt $LIFE ] && return 1 # 快到点了；没打完的由后面的作业接着打
  local i k=$(ls $K 2>/dev/null | wc -l)
  while [ $k -lt $N ]; do
    [ -d $K ] || return 1 # 这一批已经收工，文件夹删了
    if mkdir $K/$k 2>/dev/null; then case $O in up) i=$k;; mid) i=$(((k+N/2)%N));; *) i=$((N-1-k));; esac; i=$(printf %05d $i); [ -e $R/done/$i.tgz ] || grep -qs $i $R/skip || { echo $i; return 0; }; fi; k=$((k+1))
  done; return 1
}
loop() {
  local i d a x; while i=$(next); do
    d=$W/run/$i-$1; mkdir -p $d; ln -s $W/game/* $d/; a=()
    while IFS= read -r x; do x=${x//'{D}'/$d}; x=${x//'{B}'/$W/build}; x=${x//'{F}'/$W/f}; a+=("$x"); done < $W/jobs/$i
    (cd $d; mkdir -p log; timeout 170 $W/jre/bin/java "${a[@]}" > out.txt 2>&1; [ -d $R/done ] && tar czf $R/done/$i.part$$-$1 $SKIP out.txt log && mv $R/done/$i.part$$-$1 $R/done/$i.tgz)
    rm -rf $d
  done
}
idle=0 most=20 # 一来就没活：等 20 秒就走；打完一批：等下一批最多 75 秒
while [ $SECONDS -lt $LIFE ]; do
  if take $3; then echo "接 $SEEN：第 $SECONDS 秒"; for p in $(seq $1); do loop $p & done; wait; idle=0 most=75
  else [ $idle -ge $most ] && break; sleep 3; idle=$((idle+3)); fi
done; echo "用时 $SECONDS 秒"; times
'''


# 连超算不走代理：Mac 上的代理会把域名换成假地址，西南经常因此连不上，直连只要 0.1 秒。只管这两个网站，不动系统设置
DIRECT = ('.scnet.cn', '.hpccube.com')
REAL = {}  # 域名 → (真地址, 什么时候查的)


def card():
    """真网卡的名字和本机地址；找不到就是 None"""
    for n in ('en0', 'en1', 'en2', 'en3', 'en4', 'en5', 'en6', 'en7'):
        ip = subprocess.run(['ipconfig', 'getifaddr', n], capture_output=True, text=True).stdout.strip()
        if ip:
            return n
    return None


def bind(k, name):
    k.setsockopt(socket.IPPROTO_IP, 25, socket.if_nametoindex(name))  # 25 = IP_BOUND_IF：只从这张网卡出去


def real(host, name):
    """直接问国内的公共 DNS，拿真地址，记 10 分钟"""
    if host in REAL and time.time() - REAL[host][1] < 600:
        return REAL[host][0]
    q = b''.join(bytes([len(p)]) + p.encode() for p in host.split('.')) + b'\0\0\1\0\1'
    for dns in ('223.5.5.5', '119.29.29.29', '114.114.114.114'):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as k:
            try:
                bind(k, name)
                k.settimeout(2)
                tag = os.urandom(2)
                k.sendto(tag + b'\1\0\0\1\0\0\0\0\0\0' + q, (dns, 53))
                r = k.recvfrom(2048)[0]
            except OSError:
                continue
        i = 12 + len(q)
        for _ in range(int.from_bytes(r[6:8], 'big') if r[:2] == tag else 0):
            while r[i] and r[i] < 192:
                i += r[i] + 1
            i += 2 if r[i] else 1
            kind, n = int.from_bytes(r[i : i + 2], 'big'), int.from_bytes(r[i + 8 : i + 10], 'big')
            if kind == 1 and n == 4:
                REAL[host] = '.'.join(map(str, r[i + 10 : i + 14])), time.time()
                return REAL[host][0]
            i += 10 + n
    return REAL[host][0] if host in REAL else None


class Straight(http.client.HTTPSConnection):
    """从真网卡连真地址；证书照样按域名检查"""

    def connect(s):
        name = card()
        ip = name and real(s.host, name)
        if not ip:
            return super().connect()
        k = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            bind(k, name)
            k.settimeout(min(s.timeout or 40, 40))
            k.connect((ip, s.port))
            k.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            s.sock = s._context.wrap_socket(k, server_hostname=s.host)
        except BaseException:
            k.close()
            raise


class StraightHandler(urllib.request.HTTPSHandler):
    def https_open(s, q):
        return s.do_open(Straight, q, context=s._context)


STRAIGHT = urllib.request.build_opener(urllib.request.ProxyHandler({}), StraightHandler())


def way(u):
    """上传用的 curl 也走同一条路"""
    p = urllib.parse.urlparse(u)
    if not p.hostname.endswith(DIRECT):
        return []
    name = card()
    ip = name and real(p.hostname, name)
    return ['--noproxy', '*', '--interface', name, '--resolve', f'{p.hostname}:{p.port or 443}:{ip}'] if ip else []


def web(m, u, h=None, d=None, form=None, t=40, raw=False):
    b = (
        json.dumps(d).encode()
        if d is not None
        else urllib.parse.urlencode(form).encode()
        if form
        else b''
        if m == 'POST'
        else None
    )
    kind = 'application/x-www-form-urlencoded' if form else 'application/json'
    q = urllib.request.Request(u, method=m, headers={'Content-Type': kind, **(h or {})}, data=b)
    try:
        go = STRAIGHT.open if urllib.parse.urlparse(u).hostname.endswith(DIRECT) else urllib.request.urlopen
        z = go(q, timeout=t).read()
    except urllib.error.HTTPError as e:
        z = b'' if raw else e.read()
    except (OSError, http.client.HTTPException) as e:
        return b'' if raw else {'code': '网络', 'msg': str(e)[:100]}
    if raw:
        return z
    try:
        return json.loads(z)
    except ValueError:
        return {'code': '?', 'msg': z[:100].decode('utf8', 'replace')}


def good(r):
    return str(r.get('code')) == '0'


def firm(f, n=5):
    """网络偶尔会断，多试几次"""
    for k in range(n):
        r = f()
        if good(r):
            return r
        time.sleep(2 + 3 * k)
    raise RuntimeError(f'超算没答应：{r.get("code")} {r.get("msg")}')


def login():
    f = max(glob.glob(os.path.expanduser('~/Downloads/AK_SK_*.xlsx')), key=os.path.getmtime)
    z = zipfile.ZipFile(f)
    s = re.findall(
        r'<t[^>]*>([^<]*)</t>',
        ''.join(z.read(n).decode() for n in z.namelist() if n.endswith(('sharedStrings.xml', 'sheet1.xml'))),
    )
    u, a, k = s[4:7]

    def ask():
        t = str(int(time.time()))
        m = json.dumps({'accessKey': a, 'timestamp': t, 'user': u}, separators=(',', ':'))
        g = hmac.new(k.encode(), m.encode(), hashlib.sha256).hexdigest()
        return web(
            'POST',
            'https://api.scnet.cn/api/user/v3/tokens',
            {'user': u, 'accessKey': a, 'timestamp': t, 'signature': g},
        )

    return u, firm(ask)['data']


class Place:
    def __init__(s, name, queue, most, way, user, token):
        s.name, s.queue, s.most, s.way, s.user, s.h = name, queue, most, way, user, {'token': token}
        c = firm(lambda: web('GET', WEB, s.h))['data']
        first = lambda k: [q['url'] for q in c[k] if q.get('enable') == 'true']
        s.disk = first('efileUrls')[0] + '/openapi/v2/file/'
        s.home = c['clusterUserInfo']['homePath'] + '/rustwit'
        for u in first('hpcUrls'):
            r = web('GET', u + '/hpc/openapi/v2/cluster', s.h)
            if good(r):
                s.hpc, s.boss = u + '/hpc/openapi/v2/', str(r['data'][0]['id'])
                break
        else:
            raise RuntimeError('交作业的接口连不上')
        s.jobs, s.have, s.full, s.room, s.mine = [], None, False, 6, set()  # mine：这一批新交的
        s.logs = s.home + '/logs'
        s.adopt()

    q = staticmethod(lambda p: urllib.parse.quote(p, safe=''))

    def ls(s, d):
        r, k = [], 0
        while True:
            z = web('GET', f'{s.disk}list?limit=500&start={k}&order=asc&orderBy=name&path={s.q(d)}', s.h)
            if not good(z):
                return r
            L = (z.get('data') or {}).get('fileList') or []
            r += [(x['name'], int(x.get('size') or 0)) for x in L if x.get('name')]  # 偶尔有一条是空的
            k += len(L)
            if len(L) < 500:
                return r

    def mkdir(s, d):
        def go():
            r = web('POST', f'{s.disk}mkdir?path={s.q(d)}&createParents=true', s.h)
            return {'code': 0} if str(r.get('code')) == '911021' else r  # 本来就有

        firm(go)

    def put(s, f, d, name):
        def go():
            r = subprocess.run(
                [
                    'curl',
                    '-sS',
                    *way(s.disk),
                    '--max-time',
                    '400',
                    '-H',
                    '@-',
                    '--form-string',
                    'cover=cover',
                    '--form-string',
                    f'path={d}',
                ]
                + ['-F', f'file=@{f};filename={name}', s.disk + 'upload'],
                input=f'token: {s.h["token"]}\n',
                capture_output=True,
                text=True,
            )
            try:
                return json.loads(r.stdout)
            except ValueError:
                return {'code': '上传', 'msg': (r.stdout + r.stderr)[:100]}

        firm(go)

    def get(s, f):
        return web('GET', f'{s.disk}download?path={s.q(f)}', s.h, raw=True, t=60)

    def used(s):
        r = web('GET', f'{s.hpc}view/walltime/users/{s.user}', s.h)
        return float(r['data']) / 3600 if good(r) else None

    def submit(s, n):
        """最多交 n 个：小的先交；正在排队或在跑的不重复占名额。
        先只交 6 个，跑起来一大半了再加：没轮到就取消的作业，平台会算成失败"""
        n = min(n, s.room - len(s.jobs))
        free, s.full = list(s.most), False
        for _, c in s.jobs:
            if c in free:
                free.remove(c)
        for cores in free[: max(0, n)]:
            life = LIFE.get(cores, LONG)
            wall = -(-(life + 175) // 60)  # 最后一局最多打 170 秒
            job = dict(
                GAP_CMD_FILE=f'bash {s.home}/{RELAY} {cores} {s.way} {LANE} {life}',
                GAP_NNODE='1',
                GAP_NODE_STRING='',
                GAP_SUBMIT_TYPE='cmd',
            )
            job.update(
                GAP_JOB_NAME=f'rustwit-{LANE}-{cores}',
                GAP_WORK_DIR=s.logs,
                GAP_QUEUE=s.queue,
                GAP_NPROC=str(cores),
                GAP_PPN='',
                GAP_NGPU='',
            )
            job.update(GAP_NDCU='', GAP_WALL_TIME=f'00:{wall:02d}:00', GAP_EXCLUSIVE='', GAP_APPNAME='BASE', GAP_MULTI_SUB='')
            job.update(GAP_STD_OUT_FILE=s.logs + '/out.%j', GAP_STD_ERR_FILE=s.logs + '/err.%j', GAP_SCHEDULER_OPT_WEB='')
            r = web('POST', s.hpc + 'apptemplates/BASIC/BASE/job', s.h, {'strJobManagerID': s.boss, 'mapAppJobInfo': job})
            if not good(r):
                s.full = 'submit job limit' in str(r.get('msg'))
                TALK(f'  {s.name}只交上 {len(s.jobs)} 个作业：{"名额满了" if s.full else str(r.get("msg"))[:120]}')
                break
            s.jobs.append((str(r['data']), cores))
            s.mine.add(str(r['data']))

    def states(s):
        with ThreadPoolExecutor(6) as ex:
            r = list(ex.map(lambda j: web('GET', s.hpc + 'jobs/' + j[0], s.h), s.jobs))
        return [(q.get('data') or {}).get('jobStatus') or '?' if good(q) else '?' for q in r]

    def busy(s):
        """看几个打完的作业：分到的核用满了没有"""
        r = []
        for n in sorted(s.mine - {j for j, _ in s.jobs})[-6:]:
            t = s.get(f'{s.logs}/out.{n}').decode('utf8', 'replace')
            k, w, c = re.search(r'cores is: (\d+)', t), re.search(r'用时 (\d+) 秒', t), re.findall(r'(\d+)m([\d.]+)s', t)
            if k and w and int(w[1]) > 40:
                r.append(f'{sum(int(a) * 60 + float(b) for a, b in c) / int(w[1]):.1f}/{k[1]}')
        return '用了几个核 ' + ' '.join(r) if r else ''

    def adopt(s):
        """断线前同一条命令交的作业还在：认回来接着用，它们会自己接新的一批"""
        r = web('GET', f'{s.hpc}jobs?start=0&limit=60&strClusterIDList={s.boss}', s.h)
        for j in (r.get('data') or {}).get('list') or [] if good(r) else []:
            m = re.fullmatch(f'rustwit-{LANE}-(\\d+)', str(j.get('jobName')))
            if m and j['jobStatus'] in ('statQ', 'statR'):
                s.jobs.append((str(j['jobId']), int(m[1])))

    def cancel(s):
        """只取消自己交的作业"""
        if s.jobs:
            m = ';'.join(f'{s.boss},{s.user}:{j}:' for j, _ in s.jobs)
            web('DELETE', s.hpc + 'jobs', s.h, form={'jobMethod': 5, 'strJobInfoMap': m})
        s.jobs = []


def tgz(files):
    """[(名字, 内容)] → 每次都一模一样的压缩包"""
    o = io.BytesIO()
    with gzip.GzipFile(fileobj=o, mode='wb', mtime=0, compresslevel=6) as z, tarfile.open(fileobj=z, mode='w') as t:
        for n, b in files:
            i = tarfile.TarInfo(n)
            i.size, i.mode = len(b), 0o644
            t.addfile(i, io.BytesIO(b))
    return o.getvalue()


def tree(root, top, ok=lambda n: True):
    r = []
    for d, D, F in os.walk(root):
        D.sort()
        for f in sorted(F):
            n = os.path.relpath(os.path.join(d, f), root)
            if ok(n):
                r.append((f'{top}/{n}', open(os.path.join(d, f), 'rb').read()))
    return r


def game():
    ok = lambda n: not n.endswith(('.dylib', '.DS_Store', '.sh')) and not n.startswith('font/')
    hide = rb'(?m)^(lastNetwork\w+|network\w*Id\w*|uuid|lastSeen\w+|externalSAF\w+|modSAFlinks):.*'  # 玩家的名字和编号不带走
    return tgz([(n, re.sub(hide, rb'\1:', b) if n.endswith('preferences.ini') else b) for n, b in tree(P + '/.game', 'game', ok)])


sha = lambda b: hashlib.sha256(b).hexdigest()[:16]
RELAY = f'relay-{sha(WORK.encode())}.sh'
FINISHED = []  # 这个程序里已经打完的题单
# 同一条命令一条道：断了再来，接的还是自己的作业；两件事同时打也不会拿错。前一件事刚打完，想接着用它的作业，就写 RW_LANE=它的道
LANE = os.environ.get('RW_LANE') or sha(repr(sys.argv).encode())[:8]
WAIT, LOCK, ALL, LIMIT, CACHE, START = [], threading.Lock(), [], [0], {}, {}


def run(cmd, d, build):
    """代替 crew.run：把一局交出去，等结果回到 d 里"""
    e = threading.Event()
    with LOCK:
        WAIT.append((time.time(), cmd, d, build, e))
    GATE.release()  # 等成绩时让别人先准备
    e.wait()
    GATE.acquire()


GATE = threading.Semaphore(8)  # 同时准备或整理几局；两千个线程一起上会互相抢，准备要三分多钟，排队只要两秒
MANY = [0]  # 这一批一共几局：到齐了一起交
FIRST = [lambda cmd: False]  # 哪些局先打：打得久的放前面，最后就不会一大堆机器等几局


TALK = say  # 进度只上屏幕，不写进过程.txt


def dispatch():
    while True:
        time.sleep(1)
        with LOCK:
            if not WAIT or len(WAIT) < MANY[0] and time.time() - WAIT[-1][0] < 60:
                continue
            B = WAIT[:]
            WAIT.clear()
        for k in range(3):
            try:
                B = batch(B)
            except Exception as x:
                say(f'!! 超算这一批出了问题：{x!r}'[:300])
                for p in ALL:
                    p.cancel()
            B = [q for q in B if not q[4].is_set()]
            if not B:
                break
            say(f'  还有 {len(B)} 局没回来，补打')
        for q in B:
            open(q[2] + '/out.txt', 'w').write('\nTIMEOUT\n')
            q[4].set()


def spent():
    return sum(max(0, (p.used() or START[p.name]) - START[p.name]) for p in ALL)


def batch(B):
    if spent() > LIMIT[0]:
        say(f'!! 已经用了 {spent():.0f} 核时，到上限了，不再交作业')
        os._exit(4)
    t0 = time.time()
    build = B[0][3]
    if 'game' not in CACHE:
        CACHE['game'] = game()
    if build not in CACHE:
        CACHE[build] = tgz(tree(build, 'build', lambda n: n == 'rw-brain-agent.jar' or n.startswith('arena/')))
    big = {f'game-{sha(CACHE["game"])}.tgz': CACHE['game'], f'build-{sha(CACHE[build])}.tgz': CACHE[build]}
    J, F = [], {}
    for _, cmd, d, _, _ in B:
        a = []
        for x in cmd[1:]:
            n, e, v = x.partition('=')
            if e and v.startswith('/') and os.path.isfile(v) and not v.startswith(build):
                if v not in F:
                    b = open(v, 'rb').read()
                    F[v] = sha(b)
                    big['f-' + F[v]] = b
                x = f'{n}={{F}}/{F[v]}'
            a.append(x.replace(d, '{D}').replace(build, '{B}'))
        J.append(('\n'.join(a) + '\n').encode())
    order = sorted(range(len(B)), key=lambda k: (not FIRST[0](B[k][1]), sha(J[k])))  # 先后固定，断了才接得上
    B, J = [B[k] for k in order], [(f'jobs/{i:05d}', J[k]) for i, k in enumerate(order)]
    text = b''.join(b for _, b in J)
    assert b'/Users' not in text and b'/tmp' not in text, '题单里混进了本机的路径'
    names = [n for n in big if not n.startswith('f-')]
    need = f"GAME={names[0]} BUILD={names[1]} FILES='{' '.join(sorted(set(F.values())))}'\n"
    need += "SKIP='" + ' '.join(f'--exclude={q}' for q in SKIP) + "'; export SKIP\n"
    turn = str(int(t0))
    # 同一份题单总是同一个文件夹：断了再来，打完的不用重打。
    # 这次已经打完过的，换个名字：平台删旧文件夹会慢一步，用老名字会把新的也删掉
    key = text + repr(names).encode()
    again = FINISHED.count(sha(key))
    tag = 'r-' + sha(key + (b'%d' % again if again else b''))
    box = f'{P}/数据/超算/{tag}'
    os.makedirs(box, exist_ok=True)
    for n, b in {
        **big,
        'jobs.tgz': tgz(J),
        RELAY: WORK.encode(),
        'need.sh': need.encode(),
        'now': f'{tag} {turn}\n'.encode(),
    }.items():
        open(f'{box}/{n}', 'wb').write(b)

    def send(p):
        R = f'{p.home}/{tag}'
        for q in (R + '/claim-' + turn, R + '/done', p.logs):
            p.mkdir(q)
        p.mine = set()
        have = dict(p.ls(p.home))
        L = [(f'{box}/{n}', p.home, n) for n, b in big.items() if have.get(n) != len(b)]
        if have.get('jre.tgz') != os.path.getsize(JRE):
            L.append((JRE, p.home, 'jre.tgz'))
        if have.get(RELAY) != len(WORK.encode()):
            L.append((f'{box}/{RELAY}', p.home, RELAY))
        L += [(f'{box}/{n}', R, n) for n in ('jobs.tgz', 'need.sh')]
        with ThreadPoolExecutor(4) as ex:
            list(ex.map(lambda q: p.put(*q), L))
        last = p.get(f'{p.home}/now-{LANE}').decode('utf8', 'replace').split()
        p.put(f'{box}/now', p.home, f'now-{LANE}')  # 都传好了才挂牌，等着的作业马上来接
        if len(last) == 2 and last != [tag, turn] and re.fullmatch(r'r-[0-9a-f]{16}', last[0]) and last[1].isdigit():
            # 这条道上一批的领题牌作废：上一批要是没打完就被停掉了，作业还会一直打那些旧题
            web('POST', f'{p.disk}remove?paths={p.q(f"{p.home}/{last[0]}/claim-{last[1]}")}&recursive=true', p.h)
        old = [n for n, _ in p.ls(R + '/done') if n.endswith('.tgz')]
        if old:
            say(f'  {p.name}上次已经打完 {len(old)} 局')
        p.submit(-(-(len(B) - len(old)) // 8) - len(p.jobs))

    left, seen, lock, by = set(range(len(B))), set(), threading.Lock(), {p.name: 0 for p in ALL}

    def fetch(p, n):
        k = int(n[:5])
        if k not in left:
            return
        b = p.get(f'{p.home}/{tag}/done/{n}')
        try:
            t = tarfile.open(fileobj=io.BytesIO(b), mode='r:gz')
            M = [(m.name, t.extractfile(m).read()) for m in t.getmembers() if m.isfile()]
        except Exception:
            seen.discard((p.name, n))  # 没下全，下次再来
            return
        with lock:
            if k not in left:
                return
            left.discard(k)
            by[p.name] += 1
        d = B[k][2]
        for f, z in M:
            if '..' not in f and not f.startswith('/'):
                f = os.path.join(d, f)
                os.makedirs(os.path.dirname(f), exist_ok=True)
                open(f, 'wb').write(z)
        B[k][4].set()

    def watch(p):
        """一个区域：交作业，然后一直取成绩"""
        for _ in range(30):  # 文件没传好就绝不交作业：不然作业一启动就挂，还把名额占满
            try:
                send(p)
                break
            except RuntimeError as x:
                say(f'  {p.name}的文件没传上去，过一分钟再试：{x}')
                time.sleep(60)
                if not left:
                    return
        else:
            return
        look, idle, told, mine, dead = 0, 0, 0, [], 0  # mine：这个区域自己打完的；dead：结束了的作业
        with ThreadPoolExecutor(8) as ex:
            while left and time.time() - t0 < 3 * 3600:
                try:
                    new = [n for n, _ in p.ls(f'{p.home}/{tag}/done') if n.endswith('.tgz') and (p.name, n) not in seen]
                    seen.update((p.name, n) for n in new)
                    mine += [int(n[:5]) for n in new]
                    list(ex.map(lambda n: fetch(p, n), new))
                    if time.time() - look > 60:
                        look = time.time()
                        s, had = p.states(), {j for j, _ in p.jobs} & p.mine
                        p.jobs = [j for j, q in zip(p.jobs, s) if q in ('statR', 'statQ', 'statH', 'statW', 'statS', '?')]
                        dead += len(had - {j for j, _ in p.jobs})  # 上一批留下的到点收工，不算挂
                        if s.count('statR') * 2 >= len(p.jobs):  # 轮得到，就多交
                            p.room = min(20, p.room + 7)
                        if dead >= 5 and not mine:
                            say(f'!! {p.name}：{dead} 个作业都结束了，一局也没打完，不再交了')
                            break
                        if len(p.ls(f'{p.home}/{tag}/claim-{turn}')) < len(B):  # 还有没领的局：补交
                            p.submit(-(-len(left) // 8) - len(p.jobs))
                        idle = 0 if new or p.jobs or p.full else idle + 1  # 名额被别的批次占满时接着等
                        if idle > 1:
                            break  # 作业都结束了，也没有新成绩
                        TALK(
                            f'    {time.time() - t0:.0f} 秒 {p.name}：在跑 {s.count("statR")} 排队 {s.count("statQ")}；取回 {by[p.name]}，还差 {len(left)}',
                        )
                    gone = sorted(set(range(len(B))) - left - set(mine))
                    if len(gone) > told + 20 or gone and len(left) < 100 and len(gone) > told:
                        told = len(gone)
                        open(f'{box}/skip-{p.name}', 'w').write(''.join(f'{k:05d}\n' for k in gone))
                        try:
                            p.put(f'{box}/skip-{p.name}', f'{p.home}/{tag}', 'skip')
                        except RuntimeError:
                            pass
                    time.sleep(4)
                except Exception as x:
                    say(f'  {p.name}取成绩出了点问题，接着取：{x!r}'[:200])
                    time.sleep(5)

    try:
        with ThreadPoolExecutor(len(ALL)) as ex:
            list(ex.map(watch, ALL))
    finally:
        if left:  # 没打完就出了事：都取消。打完了就留着，它们会接下一批；没有下一批，过一分钟自己走
            for p in ALL:
                p.cancel()
    say(
        f'  超算 {len(B) - len(left)} 局 {time.time() - t0:.0f} 秒（{"，".join(f"{k} {v}" for k, v in by.items())}）；累计 {spent():.1f} 核时'
    )
    for p in ALL:
        busy = p.busy()
        if busy:
            say(f'    {p.name}：{busy}')
    subprocess.run(['rm', '-rf', box])
    if not left:
        FINISHED.append(sha(key))
        for p in ALL:
            web('POST', f'{p.disk}remove?paths={p.q(p.home + "/" + tag)}&recursive=true', p.h)
    return [B[k] for k in sorted(left)]


def start(limit):
    """limit：这次运行最多用多少核时"""
    assert hashlib.sha256(open(JRE, 'rb').read()).hexdigest() == JRE_SUM, 'Linux 版 Java 不对'
    user, T = login()
    for name, queue, most, way in PLACES:
        t = [q['token'] for q in T if name in q['clusterName'] and q.get('token')]
        if t:
            try:
                ALL.append(Place(name, queue, most, way, user, t[0]))
            except RuntimeError as x:
                say(f'  这次不用{name}：{x}')
    assert ALL, '超算一个区都连不上'
    for p in ALL:
        u = p.used()
        assert u is not None, p.name + ' 查不到用量'
        START[p.name] = u
    LIMIT[0] = limit
    stay = os.environ.get('RW_STAY')  # 由 tools/stay.py 看着：断线不算被停掉，接着打
    if stay:
        signal.signal(signal.SIGHUP, signal.SIG_IGN)
    for q in (signal.SIGTERM,) if stay else (signal.SIGTERM, signal.SIGHUP):
        signal.signal(q, lambda *_: ([p.cancel() for p in ALL], os._exit(1)))  # 被停掉时也要取消作业
    atexit.register(lambda: [p.cancel() for p in ALL])
    crew.ON, crew.run = True, run
    threading.Thread(target=dispatch, daemon=True).start()
