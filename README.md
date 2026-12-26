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

自学版 0.4.0，在 10 张没练过的地图上考，每局打到底，最多 25 分钟，用游戏自己的胜负规则：

| 对手 | 能从陆地走到对方家的图 | 要过海的图 |
|---|---|---|
| 原版 AI，1.8 倍收入 | 21 胜 15 平 4 负 | 0 胜 26 平 13 负 |

和上一版 0.3.1 做同样的 239 道题（对手是 1.8 倍收入的原版 AI 和自己的两个旧版本）：

| 版本 | 胜 | 平 | 负 |
|---|---|---|---|
| 0.3.1 | 70 | 93 | 76 |
| 0.4.0 | 110 | 93 | 36 |

还做不到的：要过海的图打不赢 1.8 倍收入的原版 AI；3.7 倍收入的也打不过。还没有和真人正式比过。

## 原理

买什么、单位怎么走位和集火、部队去哪里，都是学出来的，一共不到 100 万个参数。开局她会先看地图：两家之间有没有陆路，决定这局怎么打。建筑放在哪、工程兵怎么过海这些基本动作是手写的，去不去、什么时候去由她自己决定。实验记录在 [训练记录.md](训练记录.md)，计划在 [方案.md](方案.md)，失败的也都写了。

## 编译

需要 macOS、Steam 版游戏、JDK、Python 3，并把 [asm-9.7.jar](https://repo1.maven.org/maven2/org/ow2/asm/asm/9.7/asm-9.7.jar) 放进 `lib/`。

```bash
./build.sh       # 编译
./play.sh        # 用游戏副本试玩
bench/same.py    # 改完代码必跑
```

## 许可证

[MIT](LICENSE)。玩家自制，与 Corroding Games 无关，不含游戏文件。
