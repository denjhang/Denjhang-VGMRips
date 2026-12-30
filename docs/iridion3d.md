# Iridion 3D

用自备的 AI3E 原始 GSF 及[美欧标题画面](https://thumbnails.libretro.com/Nintendo%20-%20Game%20Boy%20Advance/Named_Titles/Iridion%203D%20%28USA%2C%20Europe%29.png) 生成 22 首音乐。保留原始 GSF 曲序，含片头、菜单、七关与对应首领音乐等。18 首设置循环。01、06、21 和 22 保留一次播放及最后的释放段。

```powershell
python scripts/vgmkit gba-iridion3d local/roms/GBA local/archives/GBA-title-screens VGM --jobs 2
python scripts/vgmkit verify "VGM/ZIP/Game Boy Advance/Iridion_3D_(Game_Boy_Advance).zip"
```

也可以传入单个 7z 或含 `!playlist.m3u` 的解压目录。程序在运行驱动前校验声音库、歌单、各 miniGSF 的补丁和标签。已有输出会受到保护。

## 驱动与采样

初代使用早期 GAX。每帧处理 448 个采样点，读取各声部混音前的有符号 PCM8 地址、游标、音高、包络音量、循环和方向。用乐曲段落编号和行号找循环边界。每首使用 4 到 9 个音乐声部，其中两首需要双 YMZ280B。

普通乐器共享原始采样。移动波表的窗口在不同帧可以共用一块采样 ROM，通过改变起点、终点和循环点选择不同区间。双向循环添加倒序尾段。极宽的滑音在必要时切换到不同采样率的同一乐器，并从当时的采样位置续播。波表切换的亚采样相位、音高和音量都会受到芯片精度的限制。

[Iridion II](iridion.md) 的新版 GAX 采用不同的声部结构和无符号采样。两份 II 代 GSF 中共有 27 个不同歌址。已标注版还包含可组合的标题变奏，因此用它生成全部 282 条。
