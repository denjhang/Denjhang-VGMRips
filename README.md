# Denjhang's VGMRips

这里集中存放我制作的全部音乐提取包。有些自制游戏和音乐作品可能不会被 VGMRips 收录，我也会把它们保存在这里。

在 [GitHub Releases](https://github.com/denjhang/Denjhang-VGMRips/releases) 可以按作品下载曲包，也可以下载从本地游戏文件提取 VGM、导出 NSF 和校验曲包的工具。

## VGM 曲包与工具

[v0.7.0](https://github.com/denjhang/Denjhang-VGMRips/releases/tag/v0.7.0) 新增两套 [Nintendo 64 音乐](docs/n64.md)，共 73 首。下载 [Ogre Battle 64 1.00](https://github.com/denjhang/Denjhang-VGMRips/releases/download/v0.7.0/Ogre_Battle_64_-_Person_of_Lordly_Caliber_Nintendo_64.zip)（61 首）和 [Ridge Racer 64 1.01](https://github.com/denjhang/Denjhang-VGMRips/releases/download/v0.7.0/Ridge_Racer_64_Nintendo_64.zip)（12 首）。前者需要开启 YMF292 DSP 才能听全混响声部。后者缩短了采样分页并降低播放增益，精确跳播请使用[修补过的 libvgm](scripts/vgmkit/patches/libvgm-scsp-stream-seek.patch)。

[v0.6.2](https://github.com/denjhang/Denjhang-VGMRips/releases/tag/v0.6.2) 修订 6 个曲包，共 68 首。[《超连射 MD》](docs/cho.md) Original 和 Arranged 1.05 恢复 FM 第三通道的独立算子频率。GG Aleste 3、Paperboy、Shikinjo 和 Fatal Fury Special 1.02 补齐或更正 Game Gear 标题截图。可在[在线档案馆](https://denjhang.github.io/Denjhang-VGMRips/)试听，或按[曲包清单](https://github.com/denjhang/Denjhang-VGMRips/releases/download/v0.6.2/PACKS.csv)下载。

[VGMKit v0.6.1](https://github.com/denjhang/Denjhang-VGMRips/releases/tag/v0.6.1) 补齐了 14 套曲目表。GitHub 版保留 FMP 音乐磁盘的原版封面，向论坛投稿时可用 [`pack --forum`](docs/vgmkit.md) 单独生成去掉封面的 ZIP。

[v0.6.0](https://github.com/denjhang/Denjhang-VGMRips/releases/tag/v0.6.0) 新增 39 个 GBA 曲包，共 2479 条。包括《新约·圣剑传说》音乐与音效，以及《黄金太阳》《最终幻想》《恶魔城》《洛克人》《MOTHER》《宝可梦》等作品。用[下载清单](https://github.com/denjhang/Denjhang-VGMRips/releases/download/v0.6.0/PACKS.csv)按作品选包。每个 ZIP 都附 VGZ、M3U、TXT 和标题图。

[v0.5.1](https://github.com/denjhang/Denjhang-VGMRips/releases/tag/v0.5.1) 去重后保留 38 个曲包，涵盖 Game Gear 全部 6 套、MD、32X、MSX、PC-98 等。GD3 作者栏先列作曲者，再列移植或改编者，完整署名和分工见包内 TXT。《起始之石》采用[剧情曲序 1.01](docs/b3cj.md)。附件清单见发行页的 `PACKS.csv`。

[v0.5.0](https://github.com/denjhang/Denjhang-VGMRips/releases/tag/v0.5.0) 收录 GBA《召唤之夜 铸剑物语》三作的 8 个包，共 182 首音乐、709 条音效和 884 条语音。按作品和类型分别下载，解压 ZIP 后用支持 YMZ280B 和 Game Boy DMG 的 VGM 播放器打开 M3U。语音包按游戏试听菜单排列，另附一条菜单外语音。

[v0.4.0](https://github.com/denjhang/Denjhang-VGMRips/releases/tag/v0.4.0) 收录 3 套 Mega Drive 新包和 10 套 2021 至 2025 年的存档，共 268 首。新包为《骨塵》《东方幻想乡》《东方怪绮谈》。旧包中有《Planet X3》的三种音源版本和 2025 年《If》的 15 首版。需要《If》的 27 首扩展版请下载 v0.3.0。

[v0.3.0](https://github.com/denjhang/Denjhang-VGMRips/releases/tag/v0.3.0) 新增 15 个曲包，共 224 个音乐与音效条目，涵盖 Game Gear、DOS、MSX2 和《If》的五种版本及改编。早期的 18 个曲包仍可从 [v0.2.0](https://github.com/denjhang/Denjhang-VGMRips/releases/tag/v0.2.0) 下载。解压后用支持 VGM 的播放器打开 M3U。每包附英文说明，部分附截图。

使用 Python 3.10 或更高版本。以下命令从仓库根目录运行。

```sh
python scripts/vgmkit --help
python scripts/vgmkit verify Lagrange_Point_Music_Player_MSX2.zip
python scripts/vgmkit extract lag LAGRANGEPOINT_MusicPlayer.dsk out-lag
```

工具可核对 109 套现行曲包、5575 个条目，其中有 47 套 GBA 包和 2 套 Nintendo 64 包。另保留《铸剑物语 起始之石》1.00 的历史校验。详见 [工具说明与版本范围](docs/vgmkit.md)。

本地镜像按机种放在 `local/roms/` 下，例如 `NES/`、`Mega Drive/`、`Game Gear/`、`MSX/`、`DOS/`、`FM Towns/`、`PC-98/`、`X68000/` 和 `Super Famicom/`。补丁放在对应机种的 `Patches/` 目录。

## GBA 采样与 VGM

[本地 GBA 选集](docs/gba-selection.md)包含 34 份主歌单和 3 份补充包。用 `python scripts/vgmkit gba-selection VGM` 核对解压版与 ZIP，生成 1937 条的总歌单。两作《黄金太阳》用一颗 Namco C352 播放原始乐器和合成波表，分别最多分配 24、30 路，含两层延迟。其余作品按驱动分别使用一至两颗 YMZ280B 和需要的 Game Boy DMG 通道。

`python scripts/vgmkit gba-mana` 支持[《新约·圣剑传说》美版 GSF](docs/mana.md)。43 首音乐沿用原歌单顺序、编号和英文曲名。库中另外 3 个可发声的编号单独制作成音效包。两包均有未压缩 VGM 目录和 VGZ 发行 ZIP。

本地工具 `python scripts/vgmkit gba` 支持《召唤之夜 铸剑物语》三作的指定 GSF 包。运行原 MP2K 驱动，导出独立乐器采样、YMZ280B 和 Game Boy PSG 的寄存器日志。用 `gba-pack` 生成带英日双语标签、歌单、英文说明和日版标题画面的 3 套曲包，共 182 首。见 [GBA 转换、打包与曲名来源](docs/gba.md)。

`python scripts/vgmkit gba-se` 使用完整镜像，直接生成 3 套音效包和 2 套语音包，共 709 条音效、884 条语音。每包只含 VGZ、M3U、TXT 和 PNG。

## Mapper 666 与 NSF

用本地 NES ROM 分析 Mapper 666 音频驱动，导出可独立播放的 NSF，并对照原驱动检查声部与循环。

目前的曲目导出适配《月下夜想曲》NES 移植版 **Enhanced v0.836**，整文件 CRC32 为 `40351EB5`。同一份 ROM 包含 Expansion 和 2A03 两套配乐，各 49 个 Sound Test 条目。通用文件检查器还可以读取其他 NES、NSF 和 NSFe 文件。

## 快速开始

使用 Node.js 24.2 或更高版本、npm 和 curl。以下命令在仓库根目录运行。Windows PowerShell 若限制运行 npm 脚本，可用 `npm.cmd`。

```sh
npm ci --ignore-scripts
npm run setup
npm test
```

`setup` 从[项目的网页模拟器](https://sotn.thefirstboss.com/2026-12-24_16-20-40/) 获取六个 JavaScript 模块，逐个验证 SHA-256 后放入 `reference/`。缓存匹配时可以离线运行。单元测试使用合成的静音数据，无需游戏文件。

将自备的 ROM 放到 `local/roms/NES/SotN-Enhanced-40351EB5.nes`。也可以设置环境变量 `SOTN_ROM` 指向现有文件。检查器直接接收路径参数。

```sh
npm run probe -- local/roms/NES/SotN-Enhanced-40351EB5.nes
npm run export
```

导出按顺序执行 `trace`、`compare`、`build`。程序在模拟 CPU 上运行音乐驱动，查找重复状态，复核两轮寄存器写入，最后逐帧执行生成的 NSF 并验证首次回跳。再次运行会覆盖同名输出。

| 命令 | 用途 | 本地输出 |
|---|---|---|
| `npm run probe -- <文件>` | 读取文件头，扫描曲流和入口线索 | 终端 JSON |
| `npm run trace` | 跟踪两个版本的播放状态、换页与采样 | `local/reports/tracks.json` |
| `npm run compare` | 对照硬件定序器并检查原驱动循环 | 终端统计 |
| `npm run build` | 按曲目导出并验证 NSF | `NSF/Expansion/`、`NSF/2A03/`、播放列表和曲目表 |
| `npm run samples` | 导出辅助低音、鼓采样及波表 | `Samples/` |
| `npm run partita` | 渲染第 12 曲、分离声部并生成多芯片测试文件 | `Partita/` |

后两条命令可在 `npm run export` 成功后执行。

## 听感差异

扩展版使用 NSF 芯片标志 `$3D`，保留 2A03、VRC6、FDS、MMC5、N163 和 Sunsoft 5B 的常规端口。RC666 的两路专用波表合成、回声、辅助采样和混音控制没有等价的标准 NSF 端口。第 12 曲的分轨可用来区分导出损失与播放器兼容性问题。

- [Mapper 666 寄存器、驱动与验证方法](docs/mapper666.md)
- [辅助 DMC 采样与波表](docs/samples.md)
- [Wood Carving Partita 分轨和六组音源测试](docs/partita.md)

## 仓库内容

`src/` 存放 NSF 工具，`scripts/vgmkit/` 存放 VGM 工具和发行曲目索引，`test/` 存放测试，`docs/` 存放技术笔记。仓库和发行附件不含游戏 ROM。Z80 核心来自 [superzazu/z80](https://github.com/superzazu/z80)，附带[原始许可](scripts/vgmkit/z80/LICENSE)。
