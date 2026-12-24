#!/bin/bash
# 战斗训练场：bench/drill.sh 地图片段 种子 场数 打法A 打法B [-D…]
cd "$(dirname "$0")/.."; P=$PWD; B="${RW_BUILD:-$P/build}"; m=$(ls .game/assets/maps/skirmish | grep -F "$1" | grep 'tmx$' | head -1); s=$2 n=$3 a=$4 b=$5; shift 5
d=$(mktemp -d /tmp/rwd-XXXXXX); for x in .game/*; do ln -s "$P/$x" "$d/"; done; cd "$d"
"${JAVA_BIN:-/opt/homebrew/opt/openjdk/bin}/java" -Xmx700m -XX:+UseSerialGC -XX:+UnlockExperimentalVMOptions -XX:hashCode=2 --add-opens java.base/java.lang=ALL-UNNAMED -Drwbrain.sync=true -Drwbrain.drill=true -Drwbrain.nofog=true "$@" -javaagent:$B/rw-brain-agent.jar -cp "$B/arena:game-lib.jar:libs/*" rwbrain.brain.Drill "maps/skirmish/$m" $s $n $a $b > out.txt 2>&1 </dev/null
grep -E '^(DRILL|KIND|LOOK|no such|Exception|	at rwb)' out.txt || tail -20 out.txt; rm -rf "$d"
