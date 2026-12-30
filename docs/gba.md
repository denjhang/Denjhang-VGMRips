# 《召唤之夜 铸剑物语》GSF 转 VGM

当前支持下列三套本地 GSF 包。转换器校验解压后的库数据和 miniGSF 的选曲补丁。其他版本的入口、内存布局和驱动可能不同。

| 代码 | 作品 | 条目 | 带循环 | PCM 复音峰值 | 使用的采样地址数 |
|---|---|---:|---:|---:|---:|
| AB4J | 铸剑物语 | 36 | 31 | 2 | 33 |
| BSKJ | 铸剑物语 2 | 35 | 32 | 8 | 86 |
| B3CJ | 铸剑物语 起始之石 | 111 | 102 | 8 | 190 |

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

## 转换方法

1. 在 ARM 模拟器中调用包内的初始化、选曲、垂直同步和音乐更新入口。每帧按 280896 个 GBA 时钟换算为 VGM 等待时间。
2. 在驱动进入 SoundMainRAM 前读取新音、采样地址、播放步进和左右音量，混音后读取包络和存活状态。这样保留了驱动的声部抢占和同音重触发。二代和《起始之石》使用合并为单声道之前的左右音量。
3. 每首仅把实际触发的独立采样写入 YMZ280B ROM 数据块 `67 66 86`。相同 PCM 内容共用一份。用 `5D` 控制音高、循环、声像、音量和启停，用 `B3` 记录 Game Boy PSG。没有 FIFO 录音和逐点 DAC 命令。
4. 从活跃轨道的指令地址、等待计数和模式调用栈寻找重复。快节奏曲目可能在相邻两次 VBlank 之间跨越多个节拍，必要时再比较两轮的乐器和 PSG 触发。选择声部状态接近的接缝。没有足够证据的条目保留原包的 length 时长，不追加 fade。

## 回放差异

这套输出面向 libvgm 等软件播放器。根据每曲的源采样播放速度选择 YMZ280B 时钟，减少九位音高量化误差。少数曲目的时钟超过常用硬件时钟，固定晶振的实机无法原样播放。全曲增益根据启用的芯片组合设置，补偿 libvgm 的音量差异。

YMZ280B 的插值、音高和声像精度与 GBA 有差别。没有复制 MP2K 的混音缓冲区混响、输出量化和硬件滤波。GB PSG 的包络、波表更新和循环时的振荡器相位也可能存在差异。波形和主机输出不保证逐样本相同。

技术参考包括 [MP2K 结构](https://github.com/pret/pokeemerald/blob/master/include/gba/m4a_internal.h)、[混音流程](https://github.com/pret/pokeemerald/blob/master/src/m4a_1.s)、[GBATEK](https://mgba-emu.github.io/gbatek/)、[VGM 1.71 规范](https://github.com/vgmrips/vgmplay-legacy/blob/master/VGMPlay/vgmspec171.txt) 和 [libvgm 的 YMZ280B 模拟核心](https://github.com/ValleyBell/libvgm/blob/master/emu/cores/ymz280b.c)。
