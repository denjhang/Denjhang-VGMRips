# 《约束之地》和《公主同盟》GBA 音乐包

| 游戏 | GSF | 曲目 | 循环 | 声部 |
|---|---|---:|---:|---|
| Riviera: The Promised Land | BREJ，Yeloazndevil 标注 | 37 | 36 | 8 路 PCM 和 PSG |
| Yggdra Union: We'll Never Fight Alone | BYUJ，Deathless 标注 | 58 | 50 | 8 路 PCM 和 PSG |

两份日版 GSF 由 CaitSith2 提取。需要 Python 3.10 或以上、Unicorn 2.1.4 和支持 7z 的 tar。将原始压缩包放在 `local/roms/GBA`。把 [Riviera](https://thumbnails.libretro.com/Nintendo%20-%20Game%20Boy%20Advance/Named_Titles/Riviera%20-%20Yakusoku%20no%20Chi%20Riviera%20%28Japan%29.png) 和 [Yggdra Union](https://thumbnails.libretro.com/Nintendo%20-%20Game%20Boy%20Advance/Named_Titles/Yggdra%20Union%20%28Japan%29.png) 的日版标题画面分别存为 `local/archives/GBA-title-screens/BREJ.png` 和 `BYUJ.png`。

```powershell
python scripts/vgmkit gba-sting local/roms/GBA local/archives/GBA-title-screens VGM --jobs 4
$packs = Get-ChildItem -LiteralPath 'VGM/ZIP/Game Boy Advance' | Where-Object { $_.Name -match '^(Riviera_|Yggdra_Union_).*\.zip$' }
python scripts/vgmkit verify $packs.FullName
```

也可指定单个 7z 或单份解压目录。脚本只处理匹配的两作，拒绝覆盖已有输出。散装 VGM 在 `Game Boy Advance` 中，VGZ 平铺压缩包在 `ZIP/Game Boy Advance` 中，两种输出各自包含匹配的 M3U、TXT 和标题画面。

## 声部与曲序

驱动库、原始播放列表、歌曲 ID 和补丁地址分别校验。两作的 MP2K 播放器链分别有 20 个和 18 个节点。用 Unicorn 运行原驱动，保留音符重触发、声部抢占与自然释放。YMZ280B 读取独立乐器的有符号 PCM8 采样，按合并为单声道之前的左右电平播放。PSG 寄存器写入转为 Game Boy DMG 指令。部分曲目左右声道相同。YMZ280B 的频率、声像量化与 DMG 波形模拟会带来差异。

英文名和编号沿用 GSF。日文名对照 Sting 的 [Riviera 第 2 碟](https://www.sting.co.jp/riviera/psp/special/sound/index.htm) 和 [Yggdra Union 第 1 碟](https://www.sting.co.jp/yggdra/gba/special/soundtrack/index.htm)，署名参考 [Riviera 曲目表](https://w.atwiki.jp/gamemusicbest100/pages/867.html) 和 [Yggdra Union 曲目表](https://w.atwiki.jp/gamemusicbest100/pages/94.html)。

- 《约束之地》GSF 第 15 首对应原声碟第 37 首。其后的曲目按原列表对应。
- 《公主同盟》战斗主题沿用 GSF 的固定速度。第 45、46 首在短句之后还有一个持续低音声部。第 58 首沿用原名 Battle Medley 和集体署名。实际补丁 ID 223 只播放约三秒。
- 标注时长用于估计跟踪窗口。通过轨道位置、等待计数和音符触发确认循环，再选择状态接近的接点。单次曲目跟踪至自然停止。
