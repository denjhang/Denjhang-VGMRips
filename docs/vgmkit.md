# VGMKit

## [v0.7.0](https://github.com/denjhang/Denjhang-VGMRips/releases/tag/v0.7.0) 的 Nintendo 64 曲包

本版收录 [Ogre Battle 64 和 Ridge Racer 64](n64.md) 共 73 首。解压后用支持 YMF292 的播放器打开 M3U。校验发行 ZIP 只需 Python 标准库。工具会核对 VGZ 压缩格式、曲序、曲目数据、GD3、说明和原始标题截图。

```sh
python scripts/vgmkit verify --forum Ogre_Battle_64_-_Person_of_Lordly_Caliber_Nintendo_64.zip Ridge_Racer_64_Nintendo_64.zip
```

## [v0.6.2](https://github.com/denjhang/Denjhang-VGMRips/releases/tag/v0.6.2) 的修订包

[超连射 MD](cho.md) 两版的 24 首恢复了 YM2612 第三通道特殊模式。另有 4 个 Game Gear 包更新了标题截图和说明，44 首 VGZ 保持原样。校验这 6 套时请使用本版工具和本版 ZIP。核对 v0.5.1 的原始附件时请使用 v0.6.1。

## [v0.6.1](https://github.com/denjhang/Denjhang-VGMRips/releases/tag/v0.6.1) 的封面与投稿选项

新版曲目表补入 32X、Mega Drive 和 PC-98 的 14 套、363 首。v0.5.1 的 38 个成品包均可用本版核验。《Chrono Trigger Genesis》《Final Fight MD》《PETSCII Robots》的未压缩工作包已撤下。前两作和《PETSCII Robots》MD 版取自 v0.5.1，后者的 DOS OPL2 与 PC 喇叭版在 [v0.2.0](https://github.com/denjhang/Denjhang-VGMRips/releases/tag/v0.2.0)。

默认的 `verify` 和 `pack` 接受 FMP Music Disk 两卷各自登记的可选 `Cover.jpg`，逐包核对图片摘要。游戏截图 PNG 仍须保留。选定投稿曲包并解压后，从原目录生成单独的 ZIP 即可。

```sh
python scripts/vgmkit pack --forum "FMP Music Disk Vol. 2" FMP_Music_Disk_Vol_2_forum.zip
python scripts/vgmkit verify --forum FMP_Music_Disk_Vol_2_forum.zip
```

`pack --forum` 先核验原包，再省去额外封面，保留音乐、歌单、TXT 和截图。源目录保持不变。`verify --forum` 会拒绝额外的 `Cover.jpg`。这项检查只针对包内布局，论坛是否收录由编辑决定。

## [v0.6.0](https://github.com/denjhang/Denjhang-VGMRips/releases/tag/v0.6.0) 的 39 个 GBA 包，共 2479 条

包含[《新约·圣剑传说》](mana.md)的 43 首音乐和 3 条附加音效，以及 [GBA 选集](gba-selection.md)的 37 个包、2433 条。发行附件 [PACKS.csv](https://github.com/denjhang/Denjhang-VGMRips/releases/download/v0.6.0/PACKS.csv) 列出包名、条目数和下载地址。[SHA256SUMS.txt](https://github.com/denjhang/Denjhang-VGMRips/releases/download/v0.6.0/SHA256SUMS.txt) 可核对 39 个曲包、工具包和清单。

每个 ZIP 请解压到独立目录，再用支持 YMZ280B、Game Boy DMG 和 Namco C352 的播放器打开包内 M3U。两作《黄金太阳》需要 C352，部分其他曲目需双 YMZ280B。单包使用 `python scripts/vgmkit verify 文件名.zip` 核验。普通 ZIP 解包上限为 64 MiB，已登记的 Mother 3 包为 160 MiB。每首 VGZ 解压后的 VGM 仍限 32 MiB。

从自备 GSF 生成曲包时，`gba-mana` 读取 Brownie Brown 驱动的美版 GSF。`python scripts/vgmkit gba-selection VGM` 核对选集的 37 份 ZIP 和对应的未压缩 VGM 目录，再汇总其中 34 份主歌单。

## [v0.5.1](https://github.com/denjhang/Denjhang-VGMRips/releases/tag/v0.5.1) 署名修订

GD3 的两个作者栏只列姓名或团队名，作曲在前，移植、改编在后。长名单可用姓氏或名字首字母缩写，完整署名和分工放在 TXT 的 Notes。《起始之石》音乐包更新到 1.01，保留对旧版的校验。

发行附件 `PACKS.csv` 标明每个 ZIP 的机种、曲目数和校验方式。所有 ZIP 均可对照 `SHA256SUMS.txt`。请使用 v0.6.1 核验本批曲包。历史包按完整版本校验，混用新旧版文件会导致校验失败。

## [v0.5.0](https://github.com/denjhang/Denjhang-VGMRips/releases/tag/v0.5.0) 的 8 个 GBA 包，共 1775 个条目

《召唤之夜 铸剑物语》三作的 3 套音乐包使用日版 GSF，共 182 首。另有 3 套音效包和 2 套语音包，由完整汉化版镜像直接生成，共 1593 条。见 [GBA 说明](gba.md)。

| 作品 | 音乐 | 音效 | 语音 |
|---|---:|---:|---:|
| 铸剑物语 | 36 | 139 | — |
| 铸剑物语 2 | 35 | 228 | 198 |
| 铸剑物语 起始之石 | 111 | 342 | 686 |

`verify` 对 5 套音效和语音包按文件名排序，将每个文件名、零字节分隔符和内容的 SHA-256 依次合并后校验总摘要。VGZ 用解压后的完整 VGM 计算，包含全部 GD3 字段。M3U、TXT、PNG 按包内原始字节计算。

## v0.4.0 新增的 Mega Drive 支持

这三套使用本地 ROM 的 Z80 驱动。修改版 XGM2 按 YM2612 定时器 B 推进，记录器在歌曲计数器变化时定位循环。两作《东方》还会从多组曲库共用的采样区读取 DAC 数据。需要小端主机和 C99 编译器，默认使用 gcc，可通过环境变量 CC 指定。

- [Flame Zapper Kotsujin](https://madevil666.itch.io/flame-zapper-kotsujin) 的 15 个槽位中，音测显示为 `-` 的第 7 项全程静音。其余 14 首按关卡和用途编排。[原作署名](https://www.mobygames.com/game/54104/flame-zapper-kotsujin/credits/pc98/)列出了两位作曲者，单曲分工尚未确认。
- [东方幻想乡](https://madevil666.itch.io/touhou-4) 收录开机标志音乐和音乐室 22 首。
- [东方怪绮谈](https://madevil666.itch.io/touhou-5-mystic-square-md) 收录开机标志音乐、本作 23 首和前四作 84 首。音乐室曲序来自镜像内的索引，日文名参考[旧作曲目表](https://w.atwiki.jp/toho_karaoke/pages/137.html)。

## 下载与播放

从各版发布页选取所需 ZIP。解压后用支持 VGM 的播放器打开包内 M3U。TXT 记录版本、署名、曲序和已知限制。各版本的 SHA256SUMS.txt 提供附件校验值。

### [v0.4.0](https://github.com/denjhang/Denjhang-VGMRips/releases/tag/v0.4.0) 的 13 包，共 268 个条目

| 来源 | 作品 | 包数 | 条目 |
|---|---|---:|---:|
| Mega Drive | Flame Zapper Kotsujin MD、Lotus Land Story MD、Mystic Square MD | 3 | 145 |
| 往年上架包 | If (FM Towns)、Planet X3（OPL2、PC Speaker、Tandy 1000）、Shining Crystal、SootSound Demo | 6 | 71 |
| 往年本地包 | Bare Knuckle FMP Arranged、MoonDriver Demo、NRTDRV Demo Song、OPLDRV FM-BIOS Little Selection | 4 | 52 |

6 个上架 ZIP 保留原文件。4 个本地包保留 TXT 和截图，VGM 无损压缩为 VGZ，歌单扩展名同步更新。2025 年《If》有 15 首，v0.3.0 中的扩展版有 27 首。历史包内的原始说明和署名保留当年写法。

### [v0.3.0](https://github.com/denjhang/Denjhang-VGMRips/releases/tag/v0.3.0) 新增 15 包，共 224 个条目

| 平台 | 作品 | 包数 | 条目 |
|---|---|---:|---:|
| Game Gear | Fatal Fury Special、GG Aleste 3、Paperboy、Puzzle Bobble、Shikinjo、Tempo Jr. | 6 | 73 |
| DOS | Heroes of Jin Yong、Whale's Voyage | 2 | 43 |
| MSX2 | Nuts、Pleasure Hearts | 2 | 16 |
| 多平台及改编 | If，FM Towns、PC-9801、DOS、X68000 MDX、OPLL | 5 | 92 |

《饿狼传说 Special》按关卡表核对九名角色，坂崎良主题保留完整循环。《GG Aleste 3》采用 GG2SMS v1 的驱动，五个音乐数据区与对应 GG 镜像相同。两套编曲的曲目说明分别参考 [SMS Power](https://www.smspower.org/Music/FatalFurySpecial-GG) 和 [Aleste Collection 曲目表](https://w.atwiki.jp/gamemusicbest100/pages/9036.html)。

Game Gear 曲包必须含一张经核对的 160×144 原始标题画面。1.02 修订使用 [Libretro Named_Titles](https://thumbnails.libretro.com/Sega%20-%20Game%20Gear/Named_Titles/) 的 Fatal Fury Special (USA)、GG Aleste 3 (Japan) (En) (Aleste Collection)、Paperboy (USA, Europe) 和 Shikinjou (Japan) (En)。前者替换了与美版 ROM 不符的日版截图，后三个补齐缺图。Puzzle Bobble 和 Tempo Jr. 保留已核验的 SMS Power 原图。六包的 VGZ 与播放列表均未改动。截图 SHA-256 记录在曲目表的 `extras` 中，本机原件和来源清单位于 `local/archives/GG-title-screens/`。

《金庸群侠传》片头用 YM2612 DAC 承载 PCM。Whale's Voyage 收录 OPL2 乐曲，独立 CD 音轨未包含在 VGM 包中。《If》收录全结局提示曲、FM Towns 扩展编曲和 PC-98 试玩版内嵌曲，MDX 和 OPLL 为改编集。Shikinjo 的 GG 版音乐作者和三首谜题曲的具体关卡尚未确认。Puzzle Bobble 两首约 19 秒的曲目依据循环周期和数据大小区分。

### [v0.2.0](https://github.com/denjhang/Denjhang-VGMRips/releases/tag/v0.2.0) 的 18 包，共 393 个条目

| 平台 | 作品 | 包数 | 条目 |
|---|---|---:|---:|
| MSX | Kyokugen，FM / PSG，音乐与音效分开 | 4 | 100 |
| MSX | Be-Bop Bout，FM / PSG | 2 | 34 |
| MSX | Knuckle Duster | 1 | 5 |
| MSX | Lagrange Point Music Player | 1 | 31 |
| MSX | Lilly's Saga | 1 | 20 |
| MSX | Product of Hearts，音效 | 1 | 19 |
| Mega Drive | Cho Ren Sha 68K MD，Original / Arranged | 2 | 24 |
| Mega Drive | Chrono Trigger Genesis，序章 | 1 | 27 |
| Mega Drive | Final Fight MD | 1 | 22 |
| Mega Drive | Attack of the PETSCII Robots | 1 | 11 |
| DOS | Attack of the PETSCII Robots，OPL2 / PC Speaker | 2 | 14 |
| DOS | The Legend of Sword and Fairy，OPL2 | 1 | 86 |

《仙剑》保留英文曲名和繁体中文 GD3。路线和可选事件会影响实际出现顺序。Kyokugen 的 Six-Voice Interlude 和 Three-Note Chime 仍使用描述名。PC Speaker 版通过 AY-3-8910 表示扬声器音调。音效也计入条目总数。

## 独立提取

从工具 ZIP 或仓库根目录运行。需要 Python 3.10+。支持下列指定版本，镜像内容的校验值见 [入口脚本](../scripts/vgmkit/__main__.py)。工具只读本地输入，不下载镜像。输出目录必须是新路径。成功后会得到带 GD3 的 VGZ 和按发布顺序排列的 M3U。每首解压后的 VGM 必须与发行索引中的 SHA-256 一致。

| 参数 | 输入 | 数量 |
|---|---|---:|
| lag | Tiny Yarou 的 2021 MSX 播放器，720 KiB DSK | 31 |
| lilly | Lilly's Saga 1.2，ROM 或只含一份 ROM 的 ZIP | 20 |
| cho-original | Cho Ren Sha 68K MD R37，BIN | 12 |
| cho-arranged | 同一 R37 镜像，改编模式 | 12 |
| ct | ChronoTriggerGenesis 序章 testrom.bin 或含该文件的项目 ZIP | 27 |
| ff | Final Fight MD 0.98b+，BIN | 22 |
| kots | Flame Zapper Kotsujin MD v1.1.0，BIN | 14 |
| touhou4 | Touhou 4 - Lotus Land Story MD v1.2.1，BIN | 23 |
| touhou5 | Touhou 5 - Mystic Square MD v1.3.1，BIN | 108 |
| ffs | Fatal Fury Special 美版 Game Gear，GG 或单一 GG 文件的 ZIP | 17 |
| gga3 | GG Aleste 3 GG2SMS v1，SMS 或单一 SMS 文件的 ZIP | 17 |

```sh
python scripts/vgmkit extract lag LAGRANGEPOINT_MusicPlayer.dsk out-lag
python scripts/vgmkit extract lilly Lilly.zip out-lilly
python scripts/vgmkit extract cho-original ChoRenSha_MD_R37.bin out-original
python scripts/vgmkit extract cho-arranged ChoRenSha_MD_R37.bin out-arranged
python scripts/vgmkit extract ct ChronoTriggerGenesis-main.zip out-ct
python scripts/vgmkit extract ff "Final Fight MD v098b+ Patreon test MauroXavier.bin" out-ff
python scripts/vgmkit extract kots "local/roms/Mega Drive/kotsujin_md_v1.1.0.bin" out-kots
python scripts/vgmkit extract touhou4 "local/roms/Mega Drive/touhou4_md_v1.2.1.bin" out-th4
python scripts/vgmkit extract touhou5 "local/roms/Mega Drive/touhou5_md_v1.3.1.bin" out-th5
python scripts/vgmkit extract ffs "Fatal Fury Special (USA).gg" out-ffs
python scripts/vgmkit extract gga3 "GG Aleste 3 GG2SMS v1.sms" out-gga3
```

MSX 两个入口直接读取 YM2413 寄存器流。《超连射》解析十个声部和定时器，比较连续两次循环。ct 和 ff 需要小端主机及支持 C99 的 GCC，支持用 CC 环境变量指定编译器路径。它们在临时目录编译 Z80 记录器，运行镜像中的驱动并捕获 FM、PSG 和 DAC 写入。转换可能需要数分钟。请勿使用 Python 的 -O 参数。

ffs 和 gga3 也需要 C99 编译器，默认使用 gcc，可设置 CC 指向编译器路径。程序在临时目录使用随附的 Z80 核运行本地驱动，记录每帧 PSG 和立体声端口写入，并按复核过的帧数和循环位置导出。gga3 的输入是 GG2SMS v1 移植版，原版 GG 文件不能直接用于此命令。工具包不含游戏镜像。

## 查看、校验和重打包

```sh
python scripts/vgmkit inspect "out-lag/01 Theme of Isis.vgz"
python scripts/vgmkit verify Lagrange_Point_Music_Player_MSX2.zip
python scripts/vgmkit pack unpacked-release-folder rebuilt.zip
```

inspect 接受含 GD3 的 VGM 或 VGZ。verify 对 53 套常规包检查文件清单、播放顺序、GD3 和每首解压后的完整 VGM 摘要。自 v0.3.0 起新增的常规包还校验 M3U、TXT 和随包 PNG 的摘要。11 套历史包（含[《起始之石》1.00](b3cj.md)）按原有文件名和每个文件的完整 SHA-256 校验，保留原有截图数量、文本编码和歌单。pack 接受完整发行包的文件目录，也支持将工作目录的 VGM 无损压缩为 VGZ 并同步更新包内歌单。验证整份 ZIP 请对照 SHA256SUMS.txt。

提取命令生成音乐和歌单。kots、touhou4、touhou5 还会生成英文 TXT，驱动和移植说明放在 Notes 段。曲目表的 Total 和 Loop 分别是单次时长和循环段时长。末行两项分别是整包播一遍的时长，以及每首有循环的曲子再播一个循环后的总时长。截图随发行包提供。

## 署名参考

- [Tiny Yarou 的 MSX 演示及移植说明](https://www.youtube.com/watch?v=BIPVsOjonjY)、[畑亜貴的作曲和编曲目录](https://akihata.jp/works/music/9817/)、[FC 原声复刻版](https://ac-mall.jp/emca-0021)
- [Masaki Arita 的 Knuckle Duster 制作回顾](https://note.com/m3k/n/nd32d484dc576)
- [超连射 MD](https://henrain.itch.io/cho-ren-sha-md)、[Final Fight MD](https://mxretrodev.itch.io/final-fight-md)、[ChronoTriggerGenesis](https://github.com/martinsomorg-cpu/ChronoTriggerGenesis)
