# GBA 恶魔城三作的 VGM 曲包

支持美版《晓月圆舞曲》A2CE、《月之轮回》AAME 和《白夜协奏曲》ACHE 的 GSF。运行 `python -m pip install unicorn==2.1.4` 安装 ARM 模拟器。准备自备的 GSF 归档、可读 7z 的 tar 和各作的 240 × 160 美版标题画面。

| 游戏 | GSF 归档开头 | 标题画面 |
| --- | --- | --- |
| 白夜协奏曲 | Castlevania - Harmony of Dissonance | [ACHE.png](https://thumbnails.libretro.com/Nintendo%20-%20Game%20Boy%20Advance/Named_Titles/Castlevania%20-%20Harmony%20of%20Dissonance%20%28USA%29.png) |
| 晓月圆舞曲 | Castlevania - Aria of Sorrow | [A2CE.png](https://thumbnails.libretro.com/Nintendo%20-%20Game%20Boy%20Advance/Named_Titles/Castlevania%20-%20Aria%20of%20Sorrow%20%28USA%29.png) |
| 月之轮回 | Castlevania - Circle of the Moon | [AAME.png](https://thumbnails.libretro.com/Nintendo%20-%20Game%20Boy%20Advance/Named_Titles/Castlevania%20-%20Circle%20of%20the%20Moon%20%28USA%29.png) |

```powershell
python scripts/vgmkit gba-castlevania local/roms/GBA local/archives/GBA-title-screens VGM --jobs 4
$packs = Get-ChildItem -LiteralPath 'VGM/ZIP/Game Boy Advance' -Filter 'Castlevania*.zip'
python scripts/vgmkit verify $packs.FullName
```

输入也接受单个 7z 或包含一份 `.gsflib`、`!playlist.m3u` 和所有 miniGSF 的目录。每作生成普通 VGM 文件夹与根目录平铺的 VGZ 压缩包，含 TXT、M3U、PNG 和双语 GD3。原始库与歌单通过 SHA-256 核对。

## 曲序与署名

《白夜协奏曲》保留 loveemu 修订、Vkl 标注的 GSF 原序。31 条含标题的 02a、02b 及 20a 至 20c 三个循环版本，原表没有 04。日文名参考[原声碟曲表](https://maru-chang.com/games/music.php/castlevania_byakuya/)和[游戏音测表](https://w.atwiki.jp/gamemusicbest100/pages/267.html)。英文名与分曲署名沿用 GSF。

《晓月圆舞曲》和《月之轮回》保留 Turok217 歌单的曲序、编号和英文名。《晓月圆舞曲》使用 CaitSith2 的提取版，30 首分别保留净化与结局两段，以及第 30 首无音效版。日文名与分曲署名参考[晓月圆舞曲曲目表](https://w.atwiki.jp/gamemusicbest100/pages/997.html)。

《月之轮回》使用 loveemu 的修正版，包含 19 首与附加的 99 号短曲。曲名与 GBA 编曲署名参考[月之轮回曲目表](https://w.atwiki.jp/gamemusicbest100/pages/266.html)及[美版制作人员表](https://www.mobygames.com/game/4304/castlevania-circle-of-the-moon/credits/gameboy-advance/)。第 04、18、19 首沿用 Hiroshi Mitsuoka 的英文署名。附加曲在 GSF 内标为 Unknown Jingle，参照[未使用条目记录](https://castlevania.emn178.com/cotm/secrets/unused/)改为 Unused Jingle，采用全组署名。

## 发声与循环

《白夜协奏曲》的五个 PCM 声部交给 YMZ280B，四个 PSG 声部交给 Game Boy DMG。02a、02b 和 22 的高半字指定了约 40.14 kHz 的混音率，使用库中已有的长采样。其余曲目以约 13.38 kHz 推进原驱动。为避免超高音把 YMZ280B 时钟推到部分播放器无法稳定处理的范围，对三种乐器的高速音按整除循环长度的倍率降采样，等比改变播放步长。26 条设置循环，5 条单次播放。

- 在 Unicorn 中运行原始 MP2K 驱动，逐帧记录每个独立声部的原始采样地址、音高、包络、声像和重新起音。慢速音符使用整数倍线性插值，每个原始采样点和循环位置均保留。没有导出 WAV 或录制 GBA 的混音输出。
- 晓月的八个 PCM 通道保留合并成单声道之前的左右电平。PSG 写入由 Game Boy DMG 播放。月轮配置了十二个 PCM 通道，越过第八个物理位置时启用第二颗 YMZ280B。
- 月轮 01 和 02 的补丁高半字为 12，先按原补丁切换约 42,048 Hz 的混音模式，再交给驱动选曲。这两首在原游戏内已是长采样。01 的两个声部分别触发同一个原始波形，在 1,920 帧后同时重新起音。02 仅触发一次。
- 以各轨道重复的程序位置、等待状态和音符起点核验循环，允许视频帧量化造成的轻微差异。没有复现 GBA 混音器混响和模拟滤波，YMZ 的音高和声像精度也会影响听感。
