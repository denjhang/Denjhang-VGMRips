# 《新约·圣剑传说》美版 GSF 转 VGM

支持 CaitSith2 提取、Kilu 标注的 AVSE 歌单。工具核对解压后库的 SHA-256、原始歌单、每首的补丁地址和选曲编号。仅运行这份库里的 Brownie Brown 声音驱动。其他版本需要另行核对。

## 生成与验证

使用 Python 3.10 或以上版本和 Unicorn 2.1.4。将自备的 GSF 包放入 `local/roms/GBA`，将[美版标题画面](https://thumbnails.libretro.com/Nintendo%20-%20Game%20Boy%20Advance/Named_Titles/Sword%20of%20Mana%20%28USA%2C%20Australia%29.png)保存为 `local/archives/GBA-title-screens/AVSE.png`。

```powershell
python -m pip install unicorn==2.1.4
$archive = Get-ChildItem -LiteralPath local/roms/GBA -Filter 'Sword of Mana*.7z'
python scripts/vgmkit gba-mana $archive.FullName local/archives/GBA-title-screens VGM --jobs 4
$packs = Get-ChildItem -LiteralPath 'VGM/ZIP/Game Boy Advance' -Filter 'Sword_of_Mana*.zip'
python scripts/vgmkit verify $packs.FullName
```

读取 7z 需要支持此格式的 tar。也可以传入包含 `!playlist.m3u`、`AGB-AVSE-USA.gsflib` 和 43 个 miniGSF 的目录。命令拒绝覆盖现有包。输出根目录下的 `Game Boy Advance` 放未压缩 VGM，`ZIP/Game Boy Advance` 放正式 ZIP。两种形式的歌单分别指向 VGM 和 VGZ。没有 WAV 或中间曲包。

## 顺序与署名

音乐目录沿用原歌单 01～40、91～93 的顺序、编号和英文名。前 40 首日文名参考[原声碟目录](https://www.oricon.co.jp/prof/67810/products/516531/1/)和[游戏曲目表](https://w.atwiki.jp/gamemusicbest100/pages/2842.html)。附加三首的日文名为编辑译名。伊藤贤治负责作曲，增子司负责声音程序和音效，见[制作人员表](https://www.mobygames.com/game/11202/sword-of-mana/credits/gameboy-advance/)。发行日期采用日版首发日。标题画面与 AVSE 美版一致。

库中额外的 43、44、45 号使用第 19 组采样，另列在 Sound Effects 包。标题描述声部分布，未推定游戏用途。43、45 号各声部的循环长度相差很大，同时复位分别需要约 58 分钟和 53 小时。两条均取最长声部的两个周期并保留起音，未添加循环跳转。44 号是左右两条同步循环的采样。54 号只结束轨道，没有单独声音。

## 回放原理

1. 在 Unicorn 里调用原 ARM 驱动的初始化、选曲和 VBlank 例程。每帧读取 13 条逻辑轨道，前 8 条共享 4 路 PSG，后 5 条对应 PCM。驱动根据曲目使用 2 路或 5 路 PCM。
2. 在混音前记录每个 PCM 声部的采样指针写入、播放速度和左右电平，保留同音重触发。每个波形头的三个指针分别表示起点、排他终点和循环起点。把采样原字节写入 YMZ280B ROM，每首内部按内容去重。独立记录 Game Boy PSG 寄存器。
3. 原始采样为有符号 PCM8。YMZ280B 使用 12,582,912 Hz 时钟，四档播放速度 16,384、8,192、4,096 和 2,048 Hz 都能精确表示。转换省去 GBA 混音输出时的再次量化。原始采样的带宽和精度仍有限，YMZ280B 插值、声像量化和播放器的 PSG 波形音量也会影响听感。
4. 跟踪各声部的无限跳转，区分有限重复与乐句调用。序曲各声部的共同周期为 12,480 帧。06 和 16 各有一个脉冲声部每轮相差一帧，以 PCM 的周期为准。40 保留完整尾音，移除音量归零后的长休止。93 播放到驱动自然停止。
