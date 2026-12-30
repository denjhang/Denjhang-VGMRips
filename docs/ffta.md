# 《最终幻想战略版 Advance》GBA 音乐包

使用本地 CaitSith2 提取的 GSF 合集。原有的 47 条曲目分为两组。

| 曲序 | GSF 库 | 标注 | 选曲补丁 |
|---|---|---|---|
| 01–42、90–92 | AFXE 美版 | Kilu | 0x080002B4，1 字节 |
| 93–94 | AFXJ 日版 | Dais | 0x089BB5C4，2 字节 |

按原列表保留编号、英文曲名和作曲者。最后三条沿用 GSF 中的 Unknown Song 1、2、3。日文栏为编辑译名，未查明的三首标为曲名不明。封面取自本地 AFXJ 汉化版。

标题画面由 mGBA 在无按键输入时截取第 660 帧，保留 240×160 原始分辨率。来源是 10,361,600 字节的熊组汉化 AFXJ 修订版 0，镜像 SHA-256 为 `aee65df70410f9c72c2e9b7a5ac9206b826f8559050c94018907be00ef8c4574`。全部音乐数据由原 GSF 库提供。

## 构建

需要 Python 3.10 以上版本、Unicorn 2.1.4 和支持 7z 的 tar。将原始 GSF 包放在 `local/roms/GBA`，将对应的标题画面放在 `local/archives/GBA-title-screens/AFXJ.png`。

```powershell
python scripts/vgmkit gba-ffta local/roms/GBA local/archives/GBA-title-screens VGM --jobs 3
python scripts/vgmkit verify "VGM/ZIP/Game Boy Advance/Final_Fantasy_Tactics_Advance_(Game_Boy_Advance).zip"
```

支持直接指定单个 7z 或含两个库和 `!playlist.m3u` 的解压目录。脚本先校验原始播放列表、补丁、歌曲编号和两个库的摘要。输出包括散装 VGM 与平铺的 VGZ 压缩包，以及各自匹配的 M3U、TXT 和 PNG。遇到已有输出时会停止。

## 驱动

- 美日版使用各自的 MP2K 入口。初始化在第 159 条扫描线完成。驱动的混音器会按扫描线检查每帧的时间预算，回放从 VBlank 的第 160 行进入，避免跳过音符起奏。
- 记录单声道合并前的左右音量、采样地址、音高和音符释放。YMZ280B 播放独立的 PCM8 乐器，最多同时八路。Game Boy DMG 接收转换后的 PSG 寄存器写入。省去原混音器的混响和最终输出量化，YMZ280B 的频率与声像分辨率仍会带来误差。
- 第 05 首 Crystal 的 137 秒时长仅覆盖一轮，延长跟踪窗口到 280 秒后，确认重复周期为 8158 帧。对部分短曲，最后一个音符结束后仍有长休止，保留标签长度和实际尾音中较长的一项。

本版 47 条中有 32 条设置循环，15 条单次播放。按每条日志从开头到首次跳转或结束统计，合计 53 分 37 秒，触发 47,606 次独立 PCM 音符，使用 70 个采样地址。不同地区的库分别计数。
