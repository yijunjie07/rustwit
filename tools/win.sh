#!/bin/bash
# 在 Mac 上做 Windows 版：解压就能用，不用安装。成品在 dist/铁锈大脑-Windows.zip
set -e; cd "$(dirname "$0")/../app/src-tauri"; export PATH="$HOME/.rustup/toolchains/stable-aarch64-apple-darwin/bin:/opt/homebrew/bin:$PATH" CARGO_BUILD_JOBS=${CARGO_BUILD_JOBS:-3}
nice npx --yes @tauri-apps/cli@2 build --target x86_64-pc-windows-gnu --no-bundle </dev/null
/usr/bin/python3 -I - <<'PY'
import zipfile, os
R = 'target/x86_64-pc-windows-gnu/release/'; O = '../../dist/铁锈大脑-Windows.zip'; T = '铁锈大脑/'
with zipfile.ZipFile(O, 'w', zipfile.ZIP_DEFLATED) as z:
    z.write(R + 'rw-brain-app.exe', T + '铁锈大脑.exe'); z.write(R + 'WebView2Loader.dll', T + 'WebView2Loader.dll')
    for r, _, fs in os.walk('../brains'):
        for f in sorted(fs):
            if not f.startswith('.'): z.write(os.path.join(r, f), T + 'brains/' + os.path.relpath(os.path.join(r, f), '../brains'))
print(*[f'{i.file_size:>9} {i.filename}' for i in zipfile.ZipFile(O).infolist()], sep='\n')
PY
