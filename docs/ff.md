# Final Fantasy Advance 四套原版 GSF 转 VGM

四个版本共 264 曲，沿用原版 GSF 的曲序和分段。I 和 II 共用一个标题画面及一份歌单，按原包合为一套。IV 中的两段第 17 曲、VI 的歌剧、分段战斗曲和两段结尾均独立保留。

| 版本 | GSF 地区 | 曲数 | 标题画面 |
| --- | --- | ---: | --- |
| Final Fantasy I & II - Dawn of Souls | 美国 | 62 | `BFFE.png` |
| Final Fantasy IV Advance | 日本 | 58 | `BZ4J.png` |
| Final Fantasy V Advance | 日本 | 67 | `BZ5J.png` |
| Final Fantasy VI Advance | 日本 | 77 | `BZ6J.png` |

## 构建与校验

在工程根目录执行。需要 Python、Unicorn 和可读取 7z 的 tar。GSF 原包放在 `local/roms/GBA`，标题画面放在 `local/archives/GBA-title-screens`。四张 PNG 分别取自 [Libretro 的 GBA 标题画面库](https://github.com/libretro-thumbnails/Nintendo_-_Game_Boy_Advance/tree/master/Named_Titles)。程序对每份游戏库、歌单、按歌单连接的 miniGSF 做 SHA-256 核验。运行时只需本地文件。

```powershell
python -m pip install unicorn==2.1.4
python scripts/vgmkit gba-ff local/roms/GBA local/archives/GBA-title-screens VGM --jobs 2
python scripts/vgmkit verify 'VGM/ZIP/Game Boy Advance/Final_Fantasy_I_&_II_-_Dawn_of_Souls_(Game_Boy_Advance).zip'
python scripts/vgmkit verify 'VGM/ZIP/Game Boy Advance/Final_Fantasy_IV_Advance_(Game_Boy_Advance).zip'
python scripts/vgmkit verify 'VGM/ZIP/Game Boy Advance/Final_Fantasy_V_Advance_(Game_Boy_Advance).zip'
python scripts/vgmkit verify 'VGM/ZIP/Game Boy Advance/Final_Fantasy_VI_Advance_(Game_Boy_Advance).zip'
```

也可将第一个路径改成单个 7z 文件或解压后的 GSF 目录。每套输出 `VGM/Game Boy Advance` 下的独立播放目录和 `VGM/ZIP/Game Boy Advance` 下的 ZIP。目录内的 M3U 引用 VGM，ZIP 内的 M3U 引用 VGZ。两份均有 PNG、TXT 和英日双语 GD3。复现时选择尚无同名输出的目录。

## 曲名与署名

- 英文名、曲号和署名以本地 GSF 为准。I & II 的 000 为标题画面，101 至 134 属于 I，201 至 227 属于 II。游戏日期取原包所列首次发行日期，地区按 GSF 库识别。
- 日文名以 Square Enix 曲目索引为参考，按各游戏实际曲目对应。可查 [I 与 II 的 PS 版原声](https://www.jp.square-enix.com/music/lineup/item/SQEX-10032-33.html)、[IV](https://www.jp.square-enix.com/music/lineup/item/SQEX-20056.html)、[V](https://www.jp.square-enix.com/music/lineup/item/SQEX-20059.html) 和 [VI](https://www.jp.square-enix.com/music/lineup/item/SQEX-20062.html)。GBA 特有的分段和附加曲按歌单补充说明。
- V 的 120 更正了英文所有格。VI 的 204 原名末尾少了一个字母，修正为 `Forever Rachel`。VI 的 216 文件名只有数字，标签为 `??`。按 [Square Enix 英文曲目索引](https://www.jp.square-enix.com/music/en/lineup/item/SEMO-00007-9.html) 中 Blackjack 和 Mog 之间的第 41 曲补为 `What? 2`。Windows 文件名省略问号，曲名标签与 TXT 保留。

## 转换方法

- 四份 MP2K 程序都配置了九路 PCM，采样块为每帧 304 点。用 Unicorn 调用各自初始化、选曲、主循环和垂直同步例程。补上初始化使用的 GBA BIOS 有符号除法，按原作规则保留起音、包络、抢占和立体声。
- 声部 1 至 8 交给第一颗 YMZ280B，第 9 声部交给第二颗。只用到前八个声部的曲目可以只用一颗。PSG 寄存器事件交给 Game Boy DMG。播放软件需要支持双 YMZ280B。
- 从原版 WaveData 读取每个乐器的 PCM 和循环。低音乐器通过整数倍线性插值减小音高舍入误差，循环点和播放步长同步调整。使用双芯片时补偿播放器的音量衰减。芯片音高、声像量化和原机输出级滤波仍会造成听感差异。
- 从序列轨道位置、等待时间、分支栈和起音事件确认循环，短曲保留自然尾音。流程不写 WAV，也不把混音录成整曲采样。
- VI 的 `116 The Phantom Train #1` 每 90 帧重复一次节奏，相邻两次在不同声道发声。保留第一次起音及尾音，从第 96 帧开始循环 180 帧。程序会对照之后的 180 帧，检查轨道状态和每个 PCM 事件完全一致。
- VI 的前两段歌剧序曲发声结束后仍在等待场景切换。确认全部声部释放、连续两秒没有新事件后保留最后 8 帧静音，避免曲尾被时长标签提前截断。

## 回放检查

用本机 libvgm 以 44,100 Hz 立体声、16 位输出逐曲检查。循环曲播放两个循环，单次曲播放至结尾。264 曲均有非静音输出，播放帧数与 VGM 头部一致，未检测到削波。逐项比对四个 ZIP 与解压目录，确认 264 对 VGZ 与 VGM 解压后相同，歌单仅扩展名有别。

| 游戏 | 循环 | 单次 | 双 YMZ280B | 含 DMG |
| --- | ---: | ---: | ---: | ---: |
| I & II | 50 | 12 | 59 | 43 |
| IV | 47 | 11 | 57 | 43 |
| V | 50 | 17 | 66 | 25 |
| VI | 62 | 15 | 75 | 53 |
