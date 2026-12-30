# Capcom 八套 GBA 音乐包

八套共 227 首。下表的代码取自 GSF 库文件名，PNG 以相同代码命名。标题画面来自 [Libretro 的 GBA 标题图库](https://thumbnails.libretro.com/Nintendo%20-%20Game%20Boy%20Advance/Named_Titles/)。

| 游戏 | GSF 版本 | 曲数 | 驱动 PCM 槽 | 标题图 |
|---|---|---:|---:|---|
| Final Fight One | AFFE 美版 | 19 | 8 | [AFFE.png](https://thumbnails.libretro.com/Nintendo%20-%20Game%20Boy%20Advance/Named_Titles/Final%20Fight%20One%20%28USA%29.png) |
| Mega Man & Bass | A6ME 美版 | 28 | 6 | [A6ME.png](https://thumbnails.libretro.com/Nintendo%20-%20Game%20Boy%20Advance/Named_Titles/Mega%20Man%20_%20Bass%20%28USA%29.png) |
| Mega Man Battle Chip Challenge | A89E 美版 | 16 | 10 | [A89E.png](https://thumbnails.libretro.com/Nintendo%20-%20Game%20Boy%20Advance/Named_Titles/Mega%20Man%20-%20Battle%20Chip%20Challenge%20%28USA%29.png) |
| Mega Man Battle Network | AREE 美版 | 22 | 4 | [AREE.png](https://thumbnails.libretro.com/Nintendo%20-%20Game%20Boy%20Advance/Named_Titles/Mega%20Man%20-%20Battle%20Network%20%28USA%29.png) |
| Mega Man Battle Network 3 White | A3XE 美版 | 36 | 4 | [A3XE.png](https://thumbnails.libretro.com/Nintendo%20-%20Game%20Boy%20Advance/Named_Titles/Mega%20Man%20-%20Battle%20Network%203%20-%20White%20Version%20%28USA%29.png) |
| Mega Man Battle Network 4 - Red Sun | B4WE 美版 | 34 | 4 | [B4WE.png](https://thumbnails.libretro.com/Nintendo%20-%20Game%20Boy%20Advance/Named_Titles/Mega%20Man%20-%20Battle%20Network%204%20-%20Red%20Sun%20%28USA%29.png) |
| Mega Man Battle Network 5 - Team Proto Man | BRBJ 日版 | 35 | 4 | [BRBJ.png](https://thumbnails.libretro.com/Nintendo%20-%20Game%20Boy%20Advance/Named_Titles/Rockman%20EXE%205%20-%20Team%20of%20Blues%20%28Japan%29.png) |
| Mega Man Battle Network 6 - Cybeast Gregar | BR5J 日版 | 37 | 4 | [BR5J.png](https://thumbnails.libretro.com/Nintendo%20-%20Game%20Boy%20Advance/Named_Titles/Rockman%20EXE%206%20-%20Dennoujuu%20Gregar%20%28Japan%29.png) |

沿用原始 GSF 文件名、曲序与英文标题。三代与六代无播放列表，按已有编号排列，并核对 `tracknumber` 或 `track` 标签。其余六套按 `!playlist.m3u` 排列，保留 Final Fight One 的第 99 首 Hidden 等原有编号。英文 GD3 和 TXT 曲名优先取原标签，故可能与为适应文件系统而省略标点的文件名略有出入。游戏日期采用原包给出的日版发行日期。日文曲名是编辑译名。原始音乐署名来自 GSF，日文姓名拼写参考 [別部佑介](https://w.atwiki.jp/gmcomposer/pages/43.html)、[梶野俊夫](https://www.vgmpf.com/Wiki/index.php?title=Toshio_Kajino)等作曲者资料。

**五代的版本标识有出入。** 所供文件名、GSF 标签和库名均对应 Team Proto Man（日版 Team of Blues），库内卡带头为 `ROCKEXE5_TOC / BRKJ`（Team Colonel）。这里保留用户原包的标题、曲序、35 个选曲补丁和实际库数据。封面按原包标签采用日版 Team of Blues，TXT 中也记录了库内标识。

## 生成

需要 Python 3.10 或更高版本、Unicorn 2.1.4 和支持 7z 的 tar。把原始 7z 放在 `local/roms/GBA`，标题 PNG 放在 `local/archives/GBA-title-screens`。也可单独传入其中一个 7z 文件或单作的解压目录。

```powershell
python scripts/vgmkit gba-capcom local/roms/GBA local/archives/GBA-title-screens VGM --jobs 2
$packs = Get-ChildItem -LiteralPath 'VGM/ZIP/Game Boy Advance' -Filter '*.zip' |
    Where-Object { $_.Name -match '^(Final_Fight_One|Mega_Man_&_Bass|Mega_Man_Battle_)' }
python scripts/vgmkit verify $packs.FullName
```

脚本核对库摘要、补丁及其标签摘要、曲号、补丁地址和播放列表摘要。导出散装 VGM 目录和平铺的 VGZ 压缩包，二者均含 TXT、M3U 与 PNG。已有输出会阻止覆盖。

## 驱动与回放

用原版 MP2K 跑多轨序列，按帧记录各 PCM 槽的触发、音高、左右电平和结束事件。YMZ280B 使用原有带符号 PCM8 乐器与各自的循环点，Game Boy DMG 处理实际使用的 PSG 声部。Battle Chip Challenge 的第九、十个槽使用第二颗 YMZ280B。双芯片曲目在文件头补偿 libvgm 默认减半的音量。播放端需要支持双 YMZ280B。转换省略了 GBA 混音器的混响和最终量化，YMZ280B 的音高步长、声像和插值也会影响听感。

- Mega Man & Bass 的精简库有空置的播放器表项。初始化时给这些写入留出独立的空页。
- 初代 Battle Network 将整个 SoundMain 复制到 RAM。读取声部的时点在副本内偏移 `0x70`，即序列处理结束、混音即将开始时。
- 五代直接把选曲号写入 Thumb 立即数。调用时传入同一选曲号并运行库内查表和 MPlayStart，在等待中断前返回。
- 循环依据重复的轨道位置、等待计数与音符触发确认。六代第 07、14、32 首在各声部释放后仍有长串静默等待。每首保留原标签时长与末次事件后八帧中较长的一项。
