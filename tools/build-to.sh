#!/bin/bash
# 只编译，放进另一个文件夹；不碰 build/ 和 .game/，正在打的对局不受影响。用法：tools/build-to.sh 数据/…/程序/build
set -euo pipefail
cd "$(dirname "$0")/.."
JB="${JAVA_BIN:-/opt/homebrew/opt/openjdk/bin}"; O="$1"; L="build/compile-lib.jar"
[ ! -e "$O" ] || { echo "错误：$O 已经有了，换个名字"; exit 1; }
mkdir -p "$O/arena" "$O/agent"
"$JB/javac" -nowarn --release 8 -encoding UTF-8 -cp "$L:.game/libs/*" -d "$O/arena" src/rwbrain/arena/*.java
"$JB/javac" -nowarn --release 8 -encoding UTF-8 -cp "lib/asm-9.7.jar:$L:.game/libs/*" -d "$O/agent" src/rwbrain/agent/*.java src/rwbrain/brain/*.java
"$JB/javac" -nowarn --release 8 -encoding UTF-8 -cp "$O/agent:$O/arena:$L:.game/libs/*" -d "$O/arena" src/rwbrain/drill/*.java
(cd "$O/agent" && unzip -qo "$OLDPWD/lib/asm-9.7.jar" 'org/*')
printf 'Premain-Class: rwbrain.agent.Agent\n' > "$O/agent.mf"
"$JB/jar" cfm "$O/rw-brain-agent.jar" "$O/agent.mf" -C "$O/agent" rwbrain -C "$O/agent" org
