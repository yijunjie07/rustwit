#!/bin/bash
# 打开带新大脑的游戏窗口。用的是 .play 里的副本，Steam 里的原版不受影响。
set -euo pipefail
cd "$(dirname "$0")"; P="$PWD"
G="${RW_DIR:-$HOME/Library/Application Support/Steam/steamapps/common/Rusted Warfare}"
[ -d .play ] || cp -cR .game .play
mkdir -p .play/records; cd .play
# 游戏崩溃时会自动把错误报告发给开发商；改过大脑的版本不该发
sed -i '' 's/^sendReports:.*/sendReports:false/' preferences.ini
# 这个老游戏在新 macOS 上打开窗口时偶尔会崩（原版也一样），刚启动就崩则自动重开
for try in 1 2 3 4 5; do
  start=$SECONDS
  # 崩过几次后游戏会进安全模式（关模组、改英文、降画质）；自动重开不该算进去
  sed -i '' -E 's/^(numIncompleteLoadAttempts|numLoadsSinceRunningGameOrNormalExit):.*/\1:0/' preferences.ini
  DYLD_FALLBACK_LIBRARY_PATH=. "$G/jvm-mac/Contents/Home/bin/Rusted Warfare" -Xdock:name="Rusted Warfare" -Dfile.encoding=UTF-8 -Djava.library.path=. \
    -Drwbrain.log="$PWD/records" -javaagent:"$P/build/rw-brain-agent.jar" -cp "game-lib.jar:libs/*" com.corrodinggames.rts.java.Main "$@" && { command -v node >/dev/null && node "$P/tools/report.mjs" || true; exit 0; }
  [ $((SECONDS - start)) -lt 15 ] || exit 1
done
exit 1
