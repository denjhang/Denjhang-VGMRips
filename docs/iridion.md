# Iridion II

本地 AI2E 美版 GSF 有两份。转换器使用带 `[tagged]` 的版本，核对其 gsflib 的哈希、原始 M3U 和 282 个 miniGSF 的选曲补丁。保留 loveemu 提取、Anterag 标注的编号和标题。标题画面使用 [AI2E.png](https://thumbnails.libretro.com/Nintendo%20-%20Game%20Boy%20Advance/Named_Titles/Iridion%20II%20%28USA%29.png)。

```powershell
python scripts/vgmkit gba-iridion local/roms/GBA local/archives/GBA-title-screens VGM --jobs 2
$packs = Get-ChildItem -LiteralPath 'VGM/ZIP/Game Boy Advance' -Filter 'Iridion_II*.zip'
python scripts/vgmkit verify $packs.FullName
```

- 正篇 27 首，包括 001–024 和 280–282。标题曲选用初始组合 024。025–279 另收在 Title Variations 包中。
- 原始标题曲有 20 条逻辑音轨，游戏在 0–3 中选一条主旋律、4–11 中选一对和弦、12–15 中选一条贝斯、16–19 中选一条鼓。工具先一次跟踪所有轨道，再用每个原始选择向量挑出对应的 5 路。256 个组合没有重复选择向量。
- 运行包内 GAX 初始化、同步与逐帧更新函数。读取混音内核的采样地址、终点、相对游标、步进、循环和独立音量，普通内核只推进 11 位小数游标。双向循环保留原驱动的折返控制，在 YMZ280B 中用反序尾段实现。不同起始位置和动态波表共用采样 ROM，超出有效音区的采样按二的幂次重采样。
- 循环时间取自原始模式编号跳转。Intro、Interstellar Journey 和 280–282 各播放一遍。保留单声道声像。两种输出都附有 M3U、TXT、PNG。使用支持双 YMZ280B 的播放器收听超过 8 路的曲目。
- 参考 [GAX 数据结构说明](https://gist.github.com/loveemu/9b3063ffd9a76cb18e379324e43f3251)。这里的 GAX 3 采样为无符号 PCM8，写入 YMZ280B 前转换为有符号。插值、滑音及双向循环转折时的波形和原机有差异。
