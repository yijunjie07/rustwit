#!/bin/bash
# 用本机 Steam 里的游戏编译；.game 是只读用途的副本，不提交
set -euo pipefail
cd "$(dirname "$0")"
G="${RW_DIR:-$HOME/Library/Application Support/Steam/steamapps/common/Rusted Warfare}"
JB="${JAVA_BIN:-/opt/homebrew/opt/openjdk/bin}"
rm -rf build/arena build/agent
mkdir -p .game build/arena build/agent
rsync -a --exclude jvm-mac --exclude '*.log' --exclude crashes.txt --exclude saves --exclude cache --exclude 'smart-ai*' --exclude 'SmartAI*' --exclude 'mods' --exclude rw-brain "$G/" .game/
# 玩家装了我们的 AI 时，Steam 里的 game-lib.jar 是改过的，要用备份的原版
if [ -f "$G/rw-brain/game-lib.original" ]; then cp "$G/rw-brain/game-lib.original" .game/game-lib.jar; fi
if unzip -l .game/game-lib.jar | grep -q rwbrain/; then echo '错误：.game 里不是原版游戏'; exit 1; fi
# 混淆后有的类和包重名，javac 不接受；生成只供编译用的接口库
"$JB/java" -cp lib/asm-9.7.jar tools/CompileLib.java .game/game-lib.jar build/compile-lib.jar
"$JB/javac" -nowarn --release 8 -encoding UTF-8 -cp "build/compile-lib.jar:.game/libs/*" -d build/arena src/rwbrain/arena/*.java
"$JB/javac" -nowarn --release 8 -encoding UTF-8 -cp "lib/asm-9.7.jar:build/compile-lib.jar:.game/libs/*" -d build/agent src/rwbrain/agent/*.java src/rwbrain/brain/*.java
# 战斗训练场和大脑在同一个包里，但只放进训练用的目录，不进 App
"$JB/javac" -nowarn --release 8 -encoding UTF-8 -cp "build/agent:build/arena:build/compile-lib.jar:.game/libs/*" -d build/arena src/rwbrain/drill/*.java
(cd build/agent && unzip -qo ../../lib/asm-9.7.jar 'org/*')
printf 'Premain-Class: rwbrain.agent.Agent\n' > build/agent.mf
"$JB/jar" cfm build/rw-brain-agent.jar build/agent.mf -C build/agent rwbrain -C build/agent org
