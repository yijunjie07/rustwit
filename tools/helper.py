#!/usr/bin/env python3
"""做帮手脚本，放到桌面：训练帮手-Mac.command 和 训练帮手-Windows.bat"""

import os, sys, subprocess, tempfile, urllib.request, shutil, hashlib

P = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.dont_write_bytecode = True
sys.path.insert(0, P + '/bench')
import crew

C = crew.C
os.makedirs(C, exist_ok=True)
J = '/opt/homebrew/opt/openjdk/bin/'
B = 'https://github.com/adoptium/temurin27-binaries/releases/download/jdk-27.0.1.1%2B4/OpenJDK27U-jre_'
JRE = {
    'jre-mac.tar.gz': (
        B + 'aarch64_mac_hotspot_27.0.1.1_4.tar.gz',
        '809398a4dc95ab15bfdad77b6c40921ea49d6d0333af530334e854a52e0456f4',
    ),
    'jre-win.zip': (B + 'x64_windows_hotspot_27.0.1.1_4.zip', '422b8f88a4bcb3a174fe5b4ff755c0532b26d98d11f2f67cb6349359880ca7a7'),
}
sha = lambda f: hashlib.sha256(open(f, 'rb').read()).hexdigest()
for n, (u, h) in JRE.items():
    if not os.path.exists(f'{C}/{n}') or sha(f'{C}/{n}') != h:
        subprocess.run(['curl', '-fsSL', '-o', f'{C}/{n}', u], check=True)
        assert sha(f'{C}/{n}') == h, n
t = tempfile.mkdtemp()
subprocess.run([J + 'javac', '--release', '21', '-encoding', 'UTF-8', '-d', t, P + '/tools/Worker.java'], check=True)
subprocess.run(
    [
        J + 'jar',
        '--create',
        '--file',
        C + '/worker.jar',
        '--main-class',
        'Worker',
        '--date',
        '2026-01-01T00:00:00Z',
        '-C',
        t,
        '.',
    ],
    check=True,
)
shutil.rmtree(t)
name = subprocess.run(['scutil', '--get', 'LocalHostName'], capture_output=True, text=True).stdout.strip() + '.local'
ip = subprocess.run(['ipconfig', 'getifaddr', 'en0'], capture_output=True, text=True).stdout.strip()
V = dict(
    TOKEN=crew.token(),
    ADDR=f'{name} {ip}',
    JAR=sha(C + '/worker.jar'),
    MAC=JRE['jre-mac.tar.gz'][1],
    WIN=JRE['jre-win.zip'][1],
    PORT=str(crew.PORT),
)


def fill(s):
    for k, v in V.items():
        s = s.replace(f'@{k}@', v)
    return s


mac = r'''#!/bin/zsh
# 帮忙训练铁锈战争 AI：窗口开着就帮忙，关掉就停。只在“个人文件夹/rw-brain-worker”里放东西，不用了删掉它就行。
# 里面有暗号，别发给别人。
D="${RW_HOME:-$HOME}/rw-brain-worker"; ADDR=(@ADDR@)
[[ $(sysctl -n hw.optional.arm64 2>/dev/null) == 1 ]] || { echo '这台是 Intel 芯片的 Mac，暂时帮不上忙'; exit 1 }
mkdir -p "$D" && cd "$D" || exit 1
get() {
  local said
  while [[ ! -f $1 || $(shasum -a 256 $1 | cut -c1-64) != $2 ]]; do
    for a in $ADDR; do curl --noproxy '*' -fsS --connect-timeout 4 -m 900 -o $1 http://$a:@PORT@/file/$1 2>/dev/null && break; done || { [[ -z $said ]] && echo '等那台 Mac 开始训练'; said=1; sleep 5 }
  done
}
get worker.jar @JAR@
if [[ ! -f jre/ok ]]; then echo '第一次用，正在准备'; get jre-mac.tar.gz @MAC@; rm -rf jre; mkdir jre && tar xzf jre-mac.tar.gz -C jre --strip-components 1 && touch jre/ok && rm jre-mac.tar.gz; fi
export RW_TOKEN=@TOKEN@
exec caffeinate -i jre/Contents/Home/bin/java -Xmx400m -Dstdout.encoding=UTF-8 -cp worker.jar Worker $ADDR
'''
win = r'''@echo off
rem Helps train the Rusted Warfare AI while this window is open. Everything is kept in %USERPROFILE%\rw-brain-worker.
rem Contains a secret, do not share.
chcp 65001 >nul
title Rusted Warfare AI helper
set "D=%USERPROFILE%\rw-brain-worker"
if not exist "%D%" mkdir "%D%"
cd /d "%D%"
call :get worker.jar @JAR@
if exist jre\ok goto run
echo First run, getting ready...
call :get jre-win.zip @WIN@
if exist jre rmdir /s /q jre
mkdir jre
%SystemRoot%\System32\tar.exe -xf jre-win.zip -C jre --strip-components=1
if errorlevel 1 goto broken
echo ok>jre\ok
del jre-win.zip
:run
set "RW_TOKEN=@TOKEN@"
jre\bin\java.exe -Xmx400m -Dstdout.encoding=UTF-8 -cp worker.jar Worker @ADDR@
pause
exit /b
:broken
echo Could not unpack Java. Windows 10 (1803) or newer is needed.
pause
exit /b 1
:get
if exist %1 certutil -hashfile %1 SHA256 | findstr /i /c:"%2" >nul && exit /b 0
for %%a in (@ADDR@) do curl.exe --noproxy "*" -fsS --connect-timeout 4 -m 900 -o %1 http://%%a:@PORT@/file/%1 2>nul && goto get
echo Waiting for the Mac to start training...
timeout /t 5 /nobreak >nul
goto get
'''
D = os.path.expanduser('~/Desktop/')
f = D + '训练帮手-Mac.command'
open(f, 'w').write(fill(mac))
os.chmod(f, 0o700)
open(D + '训练帮手-Windows.bat', 'wb').write(fill(win).replace('\n', '\r\n').encode('ascii'))
print('放好了：', *[x for x in os.listdir(D) if x.startswith('训练帮手')])
