<p align="center"><img src="app/src-tauri/icons/128x128@2x.png" width="128" alt="锈谋"></p>

<h1 align="center">锈谋 Rustwit</h1>

<p align="center">给《铁锈战争》（Steam 1.15）换一个自己学会打仗的 AI。纯本地，不开全图，不多拿钱。</p>

<p align="center">A self-taught AI for Rusted Warfare 1.15. Offline, no cheating.</p>

## 使用

1. 到 [Releases](https://github.com/yijunjie07/rustwit/releases) 下载 Windows（64 位）或 macOS（Apple 芯片）版，解压打开。
2. 点“安装”，再从 Steam 正常开始游戏。想换回原版，点“还原”。

macOS 第一次打开会被拦住：到“系统设置 → 隐私与安全性”，点“仍要打开”。

打完一局，可以在 App 里看复盘。

## 实力

| 对手 | 成绩 |
|---|---|
| 原版 AI，1.8 倍收入 | 31 胜 1 负 4 平 |
| 原版 AI，3.7 倍收入 | 0 胜 71 负 1 平 |
| 自己的上一代 | 297 胜 102 负 15 平 |

每局最多 25 分钟，家底到对方 4 倍就提前算赢。

## 原理

买什么、单位怎么走位和集火，都是自己和自己打了几万局学会的，一共不到 40 万个参数。部队去哪里目前还是手写规则，正在换成自己学的。实验记录在 [方案.md](方案.md)。

## 编译

需要 macOS、Steam 版游戏、JDK、Python 3，并把 [asm-9.7.jar](https://repo1.maven.org/maven2/org/ow2/asm/asm/9.7/asm-9.7.jar) 放进 `lib/`。

```bash
./build.sh       # 编译
./play.sh        # 用游戏副本试玩
bench/same.py    # 改完代码必跑
```

## 许可证

[MIT](LICENSE)。玩家自制，与 Corroding Games 无关，不含游戏文件。
