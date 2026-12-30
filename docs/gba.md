# 《召唤之夜 铸剑物语》GBA 音乐、音效和语音

## 音效和语音正式包

本地 GSF 的非音乐槽位大多已清空。`gba-se` 读取完整的汉化版镜像，支持单个 GBA 文件或仅含一个 GBA 镜像的 ZIP。版本通过解压后镜像的 SHA-256 识别，见 `scripts/vgmkit/gba_se.py`。使用 Python 3.10 以上版本和 Unicorn 2.1.4。

```powershell
python scripts/vgmkit gba-se local/roms/GBA/game.gba local/archives/GBA-title-screens VGM --jobs 4
```

上面的 `game.gba` 代表本地输入路径。每次转换一作，直接在 `VGM/ZIP/Game Boy Advance` 写入正式 ZIP。转换和校验在内存中完成，不生成 WAV、中间包或散装目录。每包内有独立 VGZ、对应的 M3U、英文 TXT 和沿用音乐包的日版标题画面。

| 代码 | 版本 | SE | 语音 | 语音顺序 |
|---|---|---:|---:|---|
| AB4J | 初代 1.0 修复版 | 139 | 0 | 未发现独立语音组 |
| BSKJ | 二代 CHS 1.0 | 228 | 198 | 全部按声音测试菜单排列 |
| B3CJ | 起始之石 CHT 1.1 | 342 | 686 | 菜单 685 条，另附 1254 号 |

- 音效用游戏的 MP2K 驱动回放，保留选曲编号。已有标题的短曲沿用音乐包标题，其他条目按音色和触发方式描述。初代 117 号在近 25 秒的休止后还有一段，单独收录。181 号的脉冲与噪声周期分别为 236、254 帧，取两个噪声周期和原有起音，未强行设循环。三代语音区内 1792、1793、1797 和 1798 号均触发方波，归入 SE。
- 语音按镜像中的菜单编号表和角色内序号排列。日文角色名和演员参考[二代演职表](https://raido.moe/staff/gba/gba_summon_night_csm_2.html)和[三代演职表](https://raido.moe/staff/gba/gba_summon_night_csm_3.html)。1254 号未列入菜单，保留原编号，未推定角色和演员。二代音效署名参考[二代制作人员表](https://www.mobygames.com/game/25123/summon-night-swordcraft-story-2/credits/gameboy-advance/)，初代和三代普通音效按声音制作单位署名。
- 776 条 WaveData 语音使用完整的原生 PCM8。另有 108 条由三代 999 号播放程序读取的 ADPCM 语音，按游戏算法解码，保留 PCM16 精度。2021、2024、2059、2073 号各有一个采样点超出条目边界，按实际可用数据截断。所有语音均以独立采样装入 YMZ280B，使用 12109824 Hz 时钟和 FNUM 127 播放，采样率为 15768 Hz。

## GSF 音乐包

当前支持下列三套本地 GSF 包。转换器校验解压后的库数据和 miniGSF 的选曲补丁。其他版本的入口、内存布局和驱动可能不同。

| 代码 | 作品 | 条目 | 带循环 | PCM 复音峰值 | 使用的采样地址数 |
|---|---|---:|---:|---:|---:|
| AB4J | 铸剑物语 | 36 | 31 | 2 | 33 |
| BSKJ | 铸剑物语 2 | 35 | 32 | 8 | 86 |
| B3CJ | 铸剑物语 起始之石 | 111 | 102 | 8 | 190 |

表中的峰值统计每帧混音前同时活跃的 PCM 声部，另计 Game Boy PSG。GBA 有两路 Direct Sound，软件可以先混合多个声部。[MP2K 的一种常见实现](https://github.com/pret/pokeemerald/blob/master/include/gba/m4a_internal.h#L156-L206)预留 12 个采样声部，游戏自行设置上限。例如[《星之卡比 镜之大迷宫》的驱动](https://github.com/jiangzhengwenjz/katam/blob/master/src/m4a.c#L59-L64)初始化为 10 路。转换器把第 1 至 8 路映射到第一颗 YMZ280B，第 9 至 12 路映射到第二颗。这里的三作均只需一颗。

## 运行

使用 Python 3.10 或以上版本。GBA 转换需要 Unicorn，实测版本为 2.1.4。直接读取 7z 还需要能解压 7z 的 tar，例如本机 Windows 的 bsdtar。也可传入已经解压的单套 GSF 目录。

```powershell
python -m pip install unicorn==2.1.4
python scripts/vgmkit gba local/roms/GBA local/gba-test --track 1
python scripts/vgmkit gba local/roms/GBA local/gba-all --jobs 4
```

输入可选单个 7z、存放这三套 7z 的目录，或含一份 gsflib 和对应 miniGSF 的目录。`--track` 对应文件名前的曲序号，例如初代的 91。输出以游戏代码分目录，使用新的输出位置可避免覆盖已有版本。

- `playlist.m3u` 按原文件编号排列，可以直接加载至支持 YMZ280B 和 DMG 的 VGM 播放器。
- 每首 VGZ 都能独立播放。文件内的 GD3 沿用原有曲名、游戏名、作者和日期字段。
- `tracks.json` 记录选曲号、时长和循环起点（以 44100 Hz 为单位）、PCM 启动次数、采样地址、音高误差和各 PSG 通道触发次数。
- `Samples` 按 WaveData 地址导出 WAV。循环乐器有 RIFF `smpl` 循环标记，`samples.json` 另存原始参考采样率和循环起点。WAV 为单声道无符号 PCM8，VGZ 内保留原始有符号 PCM8。

## 正式曲包

初代、二代沿用 1.00。第三作[《起始之石》1.01](b3cj.md) 按一条新游戏路线的首次播放顺序排列 001–039，另列对战、败北、选玩内容、前作回归曲和短曲。原版 GSF 提取编号不变。已发布的 1.00 仍可用 `verify` 校验。

将完整导出目录和相应的日版标题画面交给打包命令。封面目录使用游戏代码命名的原始 PNG，分别为 [AB4J](https://thumbnails.libretro.com/Nintendo%20-%20Game%20Boy%20Advance/Named_Titles/Summon%20Night%20-%20Craft%20Sword%20Monogatari%20%28Japan%29.png)、[BSKJ](https://thumbnails.libretro.com/Nintendo%20-%20Game%20Boy%20Advance/Named_Titles/Summon%20Night%20-%20Craft%20Sword%20Monogatari%202%20%28Japan%29.png) 和 [B3CJ](https://thumbnails.libretro.com/Nintendo%20-%20Game%20Boy%20Advance/Named_Titles/Summon%20Night%20-%20Craft%20Sword%20Monogatari%20-%20Hajimari%20no%20Ishi%20%28Japan%29.png)。例如初代的文件名为 `AB4J.png`。

```powershell
python scripts/vgmkit gba-pack local/gba-all local/archives/GBA-title-screens local/gba-release
python scripts/vgmkit verify "local/gba-release/ZIP/Game Boy Advance/Summon_Night_-_Swordcraft_Story_(Game_Boy_Advance).zip"
```

打包时按驱动选曲号匹配目录条目，替换原 GD3 并核对完整 VGM 摘要。工作目录 `Game Boy Advance` 内是未压缩 VGM 和对应的 M3U、英文 TXT、PNG。发行目录 `ZIP/Game Boy Advance` 内每作一份平铺 ZIP，使用 VGZ 和同名歌单。分离的乐器和转换报告仅保留在导出目录。

### 曲名与署名

- [初代曲表](https://w.atwiki.jp/gamemusicbest100/pages/1355.html)按驱动编号对照原包中 Dais 编排的顺序。初代的四段短曲从 91–94 连续编为 33–36，另保留 Game Over。
- [二代曲表](https://w.atwiki.jp/gamemusicbest100/pages/1478.html)对应前 34 首。第 35 首 Weapon Completed 使用 SilvrDragn23112 标注的游戏用途。
- [《起始之石》曲表](https://w.atwiki.jp/gamemusicbest100/pages/1520.html)按原选曲 ID 1–42 查名。043–073 的驱动编号 901–931 对应初代 1–31，074–107 的编号 951–984 对应二代 1–34。通过声部触发事件核对后，沿用前作名并加来源后缀。
- 108–111 的原始选曲号为 115、123、267、291。首播时点未定，沿用编者拟名 Falling Chimes、Echoing Steps、Leaping Sparks、Octave Twinkle。部分触发条件见[第三作曲序考证](b3cj.md)。
- [制作人员资料](https://w.atwiki.jp/gmcomposer/pages/168.html)和[MobyGames 的三代作曲人员表](https://www.mobygames.com/game/28500/summon-night-craft-sword-monogatari-hajimari-no-ishi/credits/gameboy-advance/)对三代的一位成员记载有出入。三代新曲采用明确列出作曲职务的名单，另有 [Bangumi](https://bangumi.tv/subject/38785) 支持，列足立美奈子、掛橋誠一、松岡耕平。选曲 ID 8（1.01 第 038 首）单独标注松岡耕平。初代回归曲沿用禎清宏、足立美奈子、松岡耕平的集体署名。集体署名表示作品级名单。

## 转换方法

1. 在 ARM 模拟器中调用包内的初始化、选曲、垂直同步和音乐更新入口。每帧按 280896 个 GBA 时钟换算为 VGM 等待时间。
2. 在驱动进入 SoundMainRAM 前读取新音、采样地址、播放步进和左右音量，混音后读取包络和存活状态。这样保留了驱动的声部抢占和同音重触发。二代和《起始之石》使用合并为单声道之前的左右音量。
3. 每首仅把实际触发的独立采样写入 YMZ280B ROM 数据块 `67 66 86`。相同 PCM 内容共用一份。用 `5D` 控制音高、循环、声像、音量和启停，用 `B3` 记录 Game Boy PSG。没有 FIFO 录音和逐点 DAC 命令。
4. 从活跃轨道的指令地址、等待计数和模式调用栈寻找重复。快节奏曲目可能在相邻两次 VBlank 之间跨越多个节拍，必要时再比较两轮的乐器和 PSG 触发。选择声部状态接近的接缝。没有足够证据的条目保留原包的 length 时长，不追加 fade。

## 回放差异

这套输出面向 libvgm 等软件播放器。根据每曲的源采样播放速度选择 YMZ280B 时钟，减少九位音高量化误差。少数曲目的时钟超过常用硬件时钟，固定晶振的实机无法原样播放。全曲增益根据启用的芯片组合设置，补偿 libvgm 的音量差异。

YMZ280B 的插值、音高和声像精度与 GBA 有差别。没有复制 MP2K 的混音缓冲区混响、输出量化和硬件滤波。GB PSG 的包络、波表更新和循环时的振荡器相位也可能存在差异。波形和主机输出不保证逐样本相同。

技术参考包括 [MP2K 结构](https://github.com/pret/pokeemerald/blob/master/include/gba/m4a_internal.h)、[混音流程](https://github.com/pret/pokeemerald/blob/master/src/m4a_1.s)、[GBATEK](https://mgba-emu.github.io/gbatek/)、[VGM 1.71 规范](https://github.com/vgmrips/vgmplay-legacy/blob/master/VGMPlay/vgmspec171.txt) 和 [libvgm 的 YMZ280B 模拟核心](https://github.com/ValleyBell/libvgm/blob/master/emu/cores/ymz280b.c)。
