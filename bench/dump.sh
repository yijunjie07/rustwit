#!/bin/bash
# 导出一张图的开局状态和全部单位数据：bench/dump.sh "地图文件名"
P="$(cd "$(dirname "$0")/.." && pwd)"; d=$(mktemp -d /tmp/rwd.XXXXXX); cd "$d"; for x in "$P"/.game/*; do ln -sfn "$x" .; done
/opt/homebrew/opt/openjdk/bin/java -Xmx640m -Drwbrain.dump=true --add-opens java.base/java.lang=ALL-UNNAMED -cp "$P/build/arena:game-lib.jar:libs/*" rwbrain.arena.Arena "maps/skirmish/${1:-[p2]Two_cold_sides (2p).tmx}" 1 0 0 1 > o.txt 2>&1
grep -E '^(MAP|TEAM|UNIT|TYPE)|Exception|Error' o.txt; rm -rf "$d"
