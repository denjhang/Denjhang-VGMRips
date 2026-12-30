# 《MOTHER 1+2》日版合辑

本地 A2UJ 压缩包把两套曲库放在一张歌单中。《MOTHER》占 101 至 148，共 48 轨。《MOTHER 2》从 201 开始，含最后 6 条附录，共 151 轨。成品照录歌单的 199 条目，保留原编号和英文文件名。日文曲名为编辑译写。原包没有收录的段落未补入。

两库都由 unknownfile 提取。前作标签出自 Disch、Warpstar、Knurek，续作标签出自 Adam Blake、SonicPanda、Datschge、Knurek。GD3 的音乐作者为铃木庆一、田中宏和。续作的原标签还列入大森昭男和上村律夫，按[游戏制作人员表](https://www.mobygames.com/game/32046/mother-12/credits/gameboy-advance/)和[续作署名资料](https://www.mobygames.com/game/6676/earthbound/credits/snes/)区分音乐制作人与作曲者，原始署名完整保留在 GD3 备注中。

## 重建

采用 Python 3.10 以上版本、Unicorn 2.1.4 和可解 7z 的 tar。把自备的 GSF 包置于 `local/roms/GBA`，准备好日版标题图 `local/archives/GBA-title-screens/A2UJ.png`。构建命令也接受含原始歌单、两套库及 miniGSF 的解压目录。输出目录需未包含同名成品。

```powershell
$set = Get-ChildItem -LiteralPath local/roms/GBA -Filter 'Mother 1+2*.7z'
python scripts/vgmkit gba-mother12 $set.FullName local/archives/GBA-title-screens VGM --jobs 2
python scripts/vgmkit verify 'VGM/ZIP/Game Boy Advance/Mother_1+2_(Game_Boy_Advance).zip'
```

## 两套驱动

两库在 `0x08B2BD04` 读取选曲编号。前作读 1 字节，续作读 2 字节。转换器核对原始库、歌单和选曲补丁的摘要，用库名和编号共同定位曲目。例如两作的首曲 ID 都是 1，续作的 903 和 906 号附录 ID 分别为 354 和 322。

前作的全部 48 轨都使用 Game Boy PSG，其中 17 轨还用到一条 PCM 声部。续作可同时发出八个独立的采样声部。转换器读取 MP2K 合并左右声道之前的声像和包络，保留采样循环、抢音和音高变化。原机混音器的混响未收录。

循环先比对活跃轨道的指令位置、等待计数与模式调用栈，再核对起音和声部状态。第 115 轨警报的周期只有 110 至 111 个视频帧，单独核对至少三轮。第 135、267、307 轨延长采集以取得两个完整周期。

## 大跨度滑音

第 201 轨的起始音从每秒约 76,109 个采样点降到 1,000 个。单独使用 YMZ280B 最接近的音高档位会在低端产生接近两个半音的误差。转换器先为同一音符选择固定采样倍率。若量化误差仍过大，就在相邻两档 FNUM 之间按时间分配余数。每段最多 32 个 VGM 时间单位，音符始终只触发一次，更新的只是音高寄存器。实测 201、208、209、240 四轨的这些片段在各次速率更新间，相对于目标采样位置的最大偏差均低于 0.03 个采样点。

## 回放检查

前作 34 轨循环，14 轨自然结束。续作 117 轨循环，34 轨自然结束。两作合计 199 轨已在 libvgm 以 44.1 kHz 立体声回放，循环曲目多走一遍。实播帧数与 VGM 头一致，全部有声，无削波。按每次 MP2K 速率指令的有效时段计，前作和续作的最大平均音高误差分别为 2.21 和 12.38 音分。
