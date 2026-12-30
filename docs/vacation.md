# 《魔法假期》AMVJ 音乐与音效

使用 loveemu 提取的日版 GSF。工具核对解压后的库和原始歌单摘要，逐一检查选曲补丁。把自备的压缩包放在 `local/roms/GBA`，把[日版标题画面](https://thumbnails.libretro.com/Nintendo%20-%20Game%20Boy%20Advance/Named_Titles/Magical%20Vacation%20%28Japan%29.png) 放在 `local/archives/GBA-title-screens/AMVJ.png`。使用 Python 3.10 以上、Unicorn 2.1.4 以及可解 7z 的 tar。输出目录需未包含这两套包。

```powershell
$source = Get-ChildItem -LiteralPath local/roms/GBA -Filter 'Magical Vacation*.7z'
python scripts/vgmkit gba-vacation $source.FullName local/archives/GBA-title-screens VGM --jobs 2
$packs = Get-ChildItem -LiteralPath 'VGM/ZIP/Game Boy Advance' -Filter 'Magical_Vacation*.zip'
python scripts/vgmkit verify $packs.FullName
```

## 编排与署名

原歌单只有 40 条数字编号和时长。英日标题及曲序由编辑推定，依据[游戏场景表](https://www.23tool.com/extra/research/mv01-bgm/)、[曲目资料](https://w.atwiki.jp/gamemusicbest100/pages/7851.html)、公开章节时长和驱动的循环周期。GSF 只保留音频相关代码，缺少剧情对照。部分场景长度相近，尤其村镇、战斗及过场音乐的对应仍待核实。通信对战排在片尾之后。GD3 备注保留每首的原始 ID，修订时可按 ID 核对 `scripts/vgmkit/vacation_titles.json`。[制作人员表](https://kovopedia.com/wiki/Staff_Credits) 将声音署名列为增子司。

驱动表共有 278 项。0 和 255 为空指针，63、76、77 只停止轨道。另 233 项在歌单之外，收录在独立音效包中，以声部和 ID 标记。49 号的两层环境声分别每 1,200 帧和 1,984 帧重复，共同周期达 148,800 帧。包中保留较长一层的两个完整周期及起音。50 号单脉冲声部保留循环。

## 声音与检查

在 Unicorn 里运行原 ARM 初始设定、选曲和 VBlank 程序。前八条逻辑轨道共用四路 Game Boy PSG，其余四条共用两个 PCM 声部。原驱动先送出四字节，再通过两只独立计时器控制采样速率。转换在每次重启计时器时取原采样起点、排他终点、循环地址及音量包络，以 `16777216 / (65536 - reload)` 还原播放速率。按曲选择 YMZ280B 时钟，保留原始 PCM8 和循环边界。PSG 写入独立的 DMG 寄存器。

36 首循环曲按各声部实际回跳的共同周期确定循环，其余四首自然结束。实测 273 个文件均通过 libvgm 44.1 kHz 内存回放，有循环的曲目再走一轮。全部有声，未检测到削波，左右声道内容一致。最大发声为两路 PCM 加四路 PSG，PCM 播放速率最大误差约 9.04 音分。
