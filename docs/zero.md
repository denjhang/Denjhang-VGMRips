# 《洛克人 Zero》四作 GSF 音乐包

| 游戏 | GSF 版本 | 条目 | 对应标题画面 |
|---|---|---:|---|
| Mega Man Zero | ARZJ 日版 | 28 | [ARZJ.png](https://thumbnails.libretro.com/Nintendo%20-%20Game%20Boy%20Advance/Named_Titles/Rockman%20Zero%20%28Japan%29.png) |
| Mega Man Zero 2 | A62E 美版 | 39 | [A62E.png](https://thumbnails.libretro.com/Nintendo%20-%20Game%20Boy%20Advance/Named_Titles/Mega%20Man%20Zero%202%20%28USA%29.png) |
| Mega Man Zero 3 | BZ3J 日版 | 40 | [BZ3J.png](https://thumbnails.libretro.com/Nintendo%20-%20Game%20Boy%20Advance/Named_Titles/Rockman%20Zero%203%20%28Japan%29.png) |
| Mega Man Zero 4 | B4ZP 欧版，另有 B4ZJ 日版结尾 | 35 | [B4ZP.png](https://thumbnails.libretro.com/Nintendo%20-%20Game%20Boy%20Advance/Named_Titles/Megaman%20Zero%204%20%28Europe%29.png) |

四份 GSF 均由 CaitSith2 提取。前三作由 CaitSith2 标注，四代由 marioman 标注。沿用原有英文文件名、编号与播放列表。GD3 沿用标签中的曲名、作者与日版发行日期，修正少数英文拼写。日文曲名栏中的场景注解为编辑译名。作者的日文姓名参考 [二代](https://store.steampowered.com/app/1263300/Mega_Man_Zero_2_Original_Soundtrack/?l=japanese)、[三代](https://store.steampowered.com/app/1263290/Mega_Man_Zero_3_Original_Soundtrack/?l=japanese)、[四代](https://store.steampowered.com/app/1263280/Mega_Man_Zero_4_Original_Soundtrack/?l=japanese)的官方原声资料。

## 生成

需要 Python 3.10 或更高版本、Unicorn 2.1.4 和支持 7z 的 tar。将用户提供的原始包放在 `local/roms/GBA`，表中四张 PNG 放在 `local/archives/GBA-title-screens` 并使用表中的文件名。

```powershell
python scripts/vgmkit gba-zero local/roms/GBA local/archives/GBA-title-screens VGM --jobs 4
$packs = Get-ChildItem -LiteralPath 'VGM/ZIP/Game Boy Advance' -Filter 'Mega_Man_Zero_*.zip'
python scripts/vgmkit verify $packs.FullName
```

也可指定单个 7z 或含原播放列表的单作目录。工具检查原播放列表、补丁文件、库摘要、补丁地址和选曲编号。遇到已有输出会停止。散装 VGM 和平铺 VGZ 压缩包分别位于 `Game Boy Advance` 和 `ZIP/Game Boy Advance`，各自附上 M3U、TXT 与 PNG。

## 声音和版本

四作的 MP2K 驱动都预留了 12 个 PCM 槽。记录原始乐器的有符号 PCM8 数据、采样循环、触发、音高和混为单声道前的左右声道电平。音符占用第 9 至 12 个槽时采用第二颗 YMZ280B。双芯片曲目在文件头将音量上调 32 级，补偿 libvgm 对两个同型号芯片各自减半的默认音量。需要支持双 YMZ280B 的播放器。

初代选曲补丁为一字节。三代的 GSF 启动代码省略了前导段，按该版入口调用四个例程。四代第 33a 和 33b 首各自在欧版与日版库中选取 160 号，分别保留。初代的标题变体也按原列表独立收录。

循环依据多轨位置、等待计数与触发事件校验，单次曲保留自然尾音。回放省略了 GBA 混音器的混响和最终量化。YMZ280B 的音高、声像精度和插值方式会影响听感。
