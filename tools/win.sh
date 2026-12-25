#!/bin/bash
# 在 Mac 上做 Windows 版：解压就能用，不用安装。成品在 dist/Rustwit-<版本>-windows.zip
set -e; cd "$(dirname "$0")/../app/src-tauri"; export PATH="$HOME/.rustup/toolchains/stable-aarch64-apple-darwin/bin:/opt/homebrew/bin:$PATH" CARGO_BUILD_JOBS=${CARGO_BUILD_JOBS:-3}
export RUSTFLAGS="--remap-path-prefix=$HOME=~" # 不把本机路径带进成品
touch build.rs # 不然换了图标也不会重新编进去
nice npx --yes @tauri-apps/cli@2 build --target x86_64-pc-windows-gnu --no-bundle </dev/null
/usr/bin/python3 -I - <<'PY'
import zipfile, os, json
V = json.load(open('tauri.conf.json'))['version']
R = 'target/x86_64-pc-windows-gnu/release/'; O = f'../../dist/Rustwit-{V}-windows.zip'; T = '锈谋/'
with zipfile.ZipFile(O, 'w', zipfile.ZIP_DEFLATED) as z:
    z.write(R + 'rustwit.exe', T + '锈谋.exe'); z.write(R + 'WebView2Loader.dll', T + 'WebView2Loader.dll')
    for r, _, fs in os.walk('../brains'):
        for f in sorted(fs):
            if not f.startswith('.'): z.write(os.path.join(r, f), T + 'brains/' + os.path.relpath(os.path.join(r, f), '../brains'))
print(*[f'{i.file_size:>9} {i.filename}' for i in zipfile.ZipFile(O).infolist()], sep='\n')
PY
