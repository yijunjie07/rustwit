#!/bin/bash
# 做 Mac 版（Apple 芯片）。成品是 dist/锈谋.app 和 dist/Rustwit-<版本>-macos.zip
set -e; cd "$(dirname "$0")/../app/src-tauri"; export PATH="$HOME/.rustup/toolchains/stable-aarch64-apple-darwin/bin:/opt/homebrew/bin:$PATH" CARGO_BUILD_JOBS=${CARGO_BUILD_JOBS:-3}
export RUSTFLAGS="--remap-path-prefix=$HOME=~" # 不把本机路径带进成品
touch build.rs # 不然换了图标也不会重新编进去
nice npx --yes @tauri-apps/cli@2 build --bundles app </dev/null
V=$(/usr/bin/python3 -I -c "import json; print(json.load(open('tauri.conf.json'))['version'])"); A=target/release/bundle/macos/锈谋.app; D=../../dist
# 链接时留下的调试符号里还有本机路径：去掉，再重新签名
strip -S "$A/Contents/MacOS/rustwit"; codesign --force --deep --sign - "$A"; if grep -aq "$HOME/" "$A/Contents/MacOS/rustwit"; then echo '错误：成品里还有本机路径'; exit 1; fi
codesign --verify --deep --strict "$A"; mkdir -p $D; rm -rf "$D/锈谋.app" "$D/Rustwit-$V-macos.zip"; ditto "$A" "$D/锈谋.app"
ditto -c -k --sequesterRsrc --keepParent "$A" "$D/Rustwit-$V-macos.zip"; ls -la $D
