# 《宝可梦》四套 GBA 曲库

四套包各自保留本地 GSF 的 `!playlist.m3u` 顺序、编号和英文文件名。GD3 英文标题按每轨的 `title`，日文标题按英文名称和游戏术语译写。曲目表和两个版本的输出均包含附录曲。以下数字只统计各自歌单内的条目。

| 游戏 | GSF 版本 | 总数 | 循环 | 单次 | 峰值 PCM 声部 | 最大音高误差 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Sapphire | AXPE 美版 | 118 | 100 | 18 | 5 | 11.23 音分 |
| Emerald | BPEE 美版 | 16 | 12 | 4 | 5 | 12.18 音分 |
| LeafGreen | BPGJ 日版 | 86 | 63 | 23 | 5 | 11.70 音分 |
| Pinball: Ruby & Sapphire | BPPJ 日版 | 38 | 31 | 7 | 6 | 11.23 音分 |

Emerald 的原始歌单只列新增 16 首。Sapphire 保留两碟和 901 至 907 号附录，LeafGreen 的 04a 至 04c 分作三首。Pinball 的 33 至 38、LeafGreen 的 94 沿用了原标签中的未知曲名，GD3 备注另附驱动 ID。

四套 GSF 均由 CaitSith2 提取。Sapphire 和 Emerald 由 Agu Fungus 标注，LeafGreen 由 ph_kom741 标注，Pinball 由 Datschge 标注。前三套按标签保留增田顺一、一之濑刚、青木森一的各轨署名。Pinball 的 GSF 没有作者栏，按[游戏制作人员表](https://www.mobygames.com/game/10161/pokemon-pinball-ruby-sapphire/credits/gameboy-advance/)采用 Kazuya Suyama、Ayumi Sano，日文姓名及与原作的关系参见[日文曲目资料](https://w.atwiki.jp/gamemusicbest100/pages/7253.html)。这是全作的声音作曲署名，部分曲目改编自《红宝石／蓝宝石》。

## 重建

需要 Python 3.10 以上、Unicorn 2.1.4 及能读取 7z 的 tar。将自备压缩包置于 `local/roms/GBA`，按表中代码把对应版本的标题图存为 `local/archives/GBA-title-screens/AXPE.png` 等。下例从四份原始压缩包分别构建。也可单独传入其中之一，或传入含原始歌单、库及 miniGSF 的解压目录。输出应使用尚未包含同名包的目录。

```powershell
$sets = Get-ChildItem -LiteralPath local/roms/GBA -Filter 'Pokemon*.7z' |
    Where-Object { $_.Name -match '^Pokemon (Sapphire|Emerald|LeafGreen|Pinball) ' }
foreach ($set in $sets) {
    python scripts/vgmkit gba-pokemon $set.FullName local/archives/GBA-title-screens VGM --jobs 2
}
$packs = Get-ChildItem -LiteralPath 'VGM/ZIP/Game Boy Advance' -Filter 'Pokemon*.zip' |
    Where-Object { $_.Name -match '^Pokemon_(Sapphire|Emerald|LeafGreen|Pinball)_' }
python scripts/vgmkit verify $packs.FullName
```

## 声部与循环

旧式 AXPE 和 BPGJ 库在 ROM 尾部存放四个 MP2K 入口。工具核对解压后的库、原始歌单、每首选曲补丁和标签摘要，再运行对应的初始化、选曲、主循环与垂直同步程序。AXPE 和 BPPJ 将每帧 PCM 计算限制在 60 条扫描线以内，而离线执行时扫描线停在第 159 行。转换器关闭这两套库的扫描线超时，并检查各轨 PCM 包络确实在推进。

YMZ280B 播放原始乐器的独立采样，按音符全程滑音范围选择采样倍率并校正循环长度。第 09 首 Battle Factory 的滑音跨越三个八度以上，将允许的最高采样率由 65,536 提高到 68,000 Hz 后，低音段可再扩大一倍。Game Boy DMG 承载 PSG 寄存器。Sapphire 和 LeafGreen 各有一首纯 PSG。原混音器的混响未收录。

循环取各轨指令位置、等待计数及模式调用栈的共同回跳，另比对起音与声部状态。Battle Tower、两版 Evolution 和 Mt. Moon 延长采集以覆盖完整周期。Rope Way、PokeFlute、Pinball 的 Opening 和 Game Over 有较长静默等待，确认全部发声事件结束后按原 GSF 标签收尾。

共 258 轨已在 libvgm 以 44.1 kHz 立体声回放，循环曲目多走一遍。实播帧数与 VGM 头记录一致，全部有声，无削波。
