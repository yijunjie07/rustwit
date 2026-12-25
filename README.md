<p align="center"><img src="app/src-tauri/icons/128x128@2x.png" width="96" alt="锈谋图标"></p>

<h1 align="center">锈谋 Rustwit</h1>

<p align="center">给《铁锈战争》（Rusted Warfare，Steam 1.15）换一个自己学会打仗的 AI。<br>完全在本地运行，不作弊：不开全图，也不多拿钱。</p>

> A self-taught AI for Rusted Warfare 1.15 (Steam). It replaces the built-in AI's brain, runs fully offline, and never cheats: no map hacks, no extra income. Unofficial fan project.

## 下载和使用

到 [Releases](https://github.com/yijunjie07/rustwit/releases) 下载。你需要自己有 Steam 正式版 1.15。

- **macOS（Apple 芯片）**：`Rustwit-<版本>-macos.zip`，解压后打开“锈谋”。App 没有苹果的付费签名，第一次会被拦住：到“系统设置 → 隐私与安全性”，点“仍要打开”。
- **Windows（64 位）**：`Rustwit-<版本>-windows.zip`，解压后双击 `锈谋.exe`。**还没有在真的 Windows 电脑上试过。**

打开后点“安装”，再从 Steam 正常开始游戏，对战里的 AI 就换成了她。想换回来，点“还原”。

安装时会先备份原版文件，再改 `game-lib.jar` 里的一个类。游戏版本对不上时，什么都不会动。

每一局打完，App 里都能看复盘：双方兵力、小地图回放、转折点，和你能从中学到什么。

## 她有多强

用训练时没见过的种子，在 9 张双人图上换边考试（2026-12-25）：

| 对手 | 成绩 |
|---|---|
| 原版 AI，1.8 倍收入 | 31 胜 1 负 4 平 |
| 原版 AI，3.7 倍收入 | 0 胜 71 负 1 平 |
| 她自己的上一代 | 297 胜 102 负 15 平 |

每局最多 25 分钟，家底达到对方 4 倍就提前算赢。3.7 倍那一行用的是训练时的考题。

还没有和真人正式打过。她现在的弱点也很清楚：特别爱造重坦克，对手换打法时不太会跟着变。

## 她是怎么想的

| 部分 | 怎么来的 |
|---|---|
| **买什么** | 31 万个参数的小型 Transformer，看战场上的每一群单位；自己和自己打了 3 万多局练出来的 |
| **猜对手** | 小网络，根据侦察到的东西猜迷雾后面还有什么 |
| **每个单位怎么打** | 3 万个参数的小网络，自己学会了走位、集火和后撤 |
| **部队去哪里** | 目前还是手写规则，正在换成自己学的（`General.java`，还没练成，默认关闭） |
| **侦察、空军、海军、建筑位置** | 目前是手写规则 |

目标是把手写的打法规则一步步都换成她自己学出来的。计划、实验和失败的尝试都写在 [方案.md](方案.md) 里。

## 自己编译

需要 macOS、Steam 版游戏、JDK 和 Python 3；做 App 还需要 Rust 和 Node。游戏文件和 ASM 不在仓库里：把 [asm-9.7.jar](https://repo1.maven.org/maven2/org/ow2/asm/asm/9.7/asm-9.7.jar) 放进 `lib/`。

```bash
./build.sh              # 从本机 Steam 里复制一份游戏来编译，不改原版
bench/same.py           # 改完代码必跑：同样的种子重打 36 局，过程必须完全一样
./play.sh               # 打开带新大脑的游戏窗口
```

训练脚本需要 `numpy` 和 `torch`，都在 `bench/` 里，每个文件开头写着用法。

## 说明

这是玩家自己做的项目，和 Corroding Games 没有关系。仓库和安装包里都不含游戏文件，只有我们自己的代码、权重，和一份只记录改动的补丁。

代码用 [MIT 许可证](LICENSE)。
