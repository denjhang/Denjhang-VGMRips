# 《宝可梦不可思议迷宫 赤之救助队》B24J

使用 CaitSith2 提取、banshiryuu 和 Knurek 标注的日版 GSF。将自备压缩包放在 `local/roms/GBA`，将[日版标题画面](https://thumbnails.libretro.com/Nintendo%20-%20Game%20Boy%20Advance/Named_Titles/Pokemon%20Fushigi%20no%20Dungeon%20-%20Aka%20no%20Kyuujotai%20%28Japan%29.png) 保存为 `local/archives/GBA-title-screens/B24J.png`。需要 Python 3.10 以上、Unicorn 2.1.4 和支持 7z 的 tar。也可传入已解压的目录。

```powershell
$source = Get-ChildItem -LiteralPath local/roms/GBA -Filter 'Pokemon Mystery Dungeon*.7z'
python scripts/vgmkit gba-rescue $source.FullName local/archives/GBA-title-screens VGM --jobs 2
$pack = Get-ChildItem -LiteralPath 'VGM/ZIP/Game Boy Advance' -Filter 'Pokemon_Mystery_Dungeon*.zip'
python scripts/vgmkit verify $pack.FullName
```

## 目录与署名

按原始 M3U 保留全部 91 条的顺序，包括短曲和最后 15 条环境音。GD3 保留英文标题与内部音效符号。前 49 条日文标题参考[救助队曲目表](https://w.atwiki.jp/gamemusicbest100/pages/2257.html)，友好区域、短曲和环境音由编辑依英文标题及内部名称译写。[原作音乐](https://www.mobygames.com/game/24495/pokemon-mystery-dungeon-red-rescue-team/credits/gameboy-advance/)由饭吉新和石纲淳泰共同署名。

## 转换与循环

工具核对库及歌单摘要、选曲地址和编号后执行 MP2K。每帧读取至多五条独立 PCM 声部及四条 PSG 声部。保留包络、抢音、立体声位置、波形循环点与乐句跳转。原混音器的混响未写入 VGM。

个别乐器以每秒约 345,478 个采样点的速度读出。若所有音符直接共用这个量程，低音的音高误差会超过一个半音。转换器按音符的完整滑音范围选取采样倍率，低音以线性插值扩展，高音分别对起音区和循环区分组取均值。根据新旧循环长度比补偿播放速度。同一个音符始终占用一个独立声部。实测最大误差为 11.86 音分。

70 条保留循环，21 条自然结束。第 25 条的时长标签短于两个完整周期，沿用指令位置和触发事件匹配验证。第 59 条播放到驱动自然停止，保留标签结束后约五秒的尾声。较长环境音的标签只包含一次循环，最长超过十二分钟。额外跟踪十二秒，核对每个活跃轨道的序列位置、等待计数和模式调用栈，确认回跳后的重叠部分。

91 条已在本机 libvgm 按 44.1 kHz 立体声完整回放，有循环的曲目再走一轮。总帧数与 VGM 头一致，所有文件左右声道均有差异，未检测到静音或削波。
