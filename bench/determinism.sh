#!/bin/bash
# 同种子跑两次、不同种子跑一次；9 张双人图。相同种子的 trace 必须完全一致
set -u
P="$(cd "$(dirname "$0")/.." && pwd)"; W=$(mktemp -d /tmp/rwb-det.XXXXXX); export P W
one() { d="$W/$1"; mkdir -p "$d"; cd "$d"; for x in "$P"/.game/*; do ln -sfn "$x" .; done
  "${JAVA_BIN:-/opt/homebrew/opt/openjdk/bin}/java" -Xmx640m -XX:+UnlockExperimentalVMOptions -XX:hashCode=${HASH:-2} --add-opens java.base/java.lang=ALL-UNNAMED -Drwbrain.sync=true -javaagent:"$P/build/rw-brain-agent.jar" -cp "$P/build/arena:game-lib.jar:libs/*" rwbrain.arena.Arena "maps/skirmish/$2" "$3" 2 2 "${MIN:-20}" > out.txt 2>&1
  grep '^ARENA' out.txt > "$W/$1.txt" || tail -5 out.txt; }
export -f one
i=0; while read -r m; do i=$((i+1)); for s in 1a 1b 2a; do printf '%s\0' "$i-$s" "$m" "${s%?}"; done; done < <(ls "$P/.game/assets/maps/skirmish" | grep '^\[p2\].*tmx$') > "$W/jobs"
xargs -0 -n3 -P6 bash -c 'one "$@"' _ < "$W/jobs"
i=0; while read -r m; do i=$((i+1)); t() { sed 's/ ms=[0-9]*//' "$W/$i-$1.txt"; }
  a=$(t 1a); [ -n "$a" ] && [ "$a" = "$(t 1b)" ] && r=一致 || r=不一致; [ "$a" = "$(t 2a)" ] && q=相同 || q=不同
  same=$(python3 -c 'import sys
a,b=[x.split("trace=")[-1].split() for x in sys.argv[1:]]
k=0
while k<min(len(a),len(b)) and a[k]==b[k]: k+=1
print(k*0.5)' "$a" "$(t 1b)")
  echo "$m | 一致到 $same 分钟 | 同种子:$r | 换种子:$q | $(cut -d' ' -f2-6 "$W/$i-1a.txt")"; done < <(ls "$P/.game/assets/maps/skirmish" | grep '^\[p2\].*tmx$')
rm -rf "$W"
