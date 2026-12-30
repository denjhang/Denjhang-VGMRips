# MOTHER 3 原版 GSF 转 VGM

使用日本版 A3UJ 原始 GSF。保留 UNKNOWNFILE 提取、Blitz Lunar 和 ugetab 标注的 276 首音乐。程序会检查声音库、原歌单与按序连接的 miniGSF 文件的 SHA-256。HQ Sound Mixing Hack 版另有 8 个选曲编号，单独制作补充包。

## 生成

把自备的 `Mother 3 (2006-04-20)*.7z` 放入 `local/roms/GBA`，准备 [240 × 160 日版标题画面](https://thumbnails.libretro.com/Nintendo%20-%20Game%20Boy%20Advance/Named_Titles/Mother%203%20%28Japan%29.png) 为 `local/archives/GBA-title-screens/A3UJ.png`。需要可读取 7z 的 tar，也可直接传入解压后的 GSF 目录。

```powershell
python -m pip install unicorn==2.1.4
python scripts/vgmkit gba-mother local/roms/GBA local/archives/GBA-title-screens VGM --jobs 4
python scripts/vgmkit gba-mother-extra local/roms/GBA local/archives/GBA-title-screens VGM
python scripts/vgmkit verify 'VGM/ZIP/Game Boy Advance/Mother_3_(Game_Boy_Advance).zip'
```

本地播放目录为 `VGM/Game Boy Advance/Mother 3`。ZIP 内的 M3U 指向 VGZ，文件夹内的 M3U 指向 VGM。两份都附上 TXT、PNG 和英日双语 GD3 标签。

## 曲名、顺序与回放

补充包 `Mother 3 (Additional Tracks)` 的输入目录须同时包含原版和 HQ 版的两个 7z。逐个比较选曲编号后，原版 276 条和 HQ 版 281 条共有 273 个编号。补充包保留 Scott Rob Rubin 标注的 313–317、907、908 和 999，最后一首原题为 Unknown Jingle。HQ 版的程序改变了混音时左右电平的存放位置，转换器在内存中复用原版 MP2K 驱动代码，歌曲表、序列和采样均取自提供的 HQ 库。两个源文件保持原样。第一段礼物盒音乐以 105、106 帧交替的短周期重复，取第 212 到 318 帧之间的稳定段作为循环。该包保留各声部的事件，省略 HQ 混音器的最终处理。

- 沿用游戏内 Sound Player 的 001 至 250 和 GSF 补充的 901 至 926。英文曲名保留标签中的原始标点，文件名沿用 GSF 已处理的版本。前 250 首的日文名参照[游戏音乐曲目索引](https://w.atwiki.jp/gamemusicbest100/pages/1624.html)。附加的 26 首使用编辑译名。
- 在 Unicorn 中执行原始 MP2K 程序，按帧推进输出环形缓冲区，跟踪 12 个 PCM 声部的起音、采样、循环、音高和左右电平。由 YMZ280B 播放独立乐器，第 9 至 12 号物理声部由第二颗芯片承载。PSG 寄存器写入交给 Game Boy DMG。没有新建整曲混音采样。
- 慢速乐器使用整数倍线性插值，保留每个原始采样点和循环起点。203、232、236、244、917 中的高速采样需要更高的芯片时钟，插值倍率相应调整。917 中有两种极高音会使部分播放器异常退出，仅这两种音符的乐器波形按每四点取平均，播放步长和循环起点同步除以四，完整保留循环时长。VGM 播放器的音高、声像量化、模拟滤波和 GBA 混音器处理均会影响听感。
- 曲包共 220 条循环、56 条单次播放，210 条使用双 YMZ280B，66 条包含 DMG。240 完全由 DMG 发声。若 GSF 时长只覆盖一个乐段，则继续跟踪直至核实循环或等到尾音结束。附加曲 920 的时长标签为 16 秒，完整循环需要 1,800 帧。
