# 《黄金太阳》两作

从本地美版 AGSE 与 AGFE 的原始 GSF 库生成正式 VGM 目录和 VGZ 压缩包。每首都能独立播放。两种格式都有对应的 M3U、英文说明、标题图和双语 GD3。

| 游戏 | 条目 | 循环 | 含合成音色 | PCM 配置 | 每帧样本 |
|---|---:|---:|---:|---:|---:|
| Golden Sun | 58 | 42 | 27 | 8 | 352 |
| Golden Sun - The Lost Age | 110 | 95 | 46 | 10 | 528 |

## 运行

使用 Python 3.10 以上版本、Unicorn 2.1.4 和能解压 7z 的 tar。输入可以是单个 7z、单套解包目录或包含两作的目录。目录模式只查找文件名以 Golden Sun 开头的 7z。提供 [AGSE.png](https://thumbnails.libretro.com/Nintendo%20-%20Game%20Boy%20Advance/Named_Titles/Golden%20Sun%20%28USA%2C%20Europe%29.png) 和 [AGFE.png](https://thumbnails.libretro.com/Nintendo%20-%20Game%20Boy%20Advance/Named_Titles/Golden%20Sun%20-%20The%20Lost%20Age%20%28USA%2C%20Europe%29.png) 两张美版标题图。使用空的输出位置。

```powershell
python scripts/vgmkit gba-golden local/roms/GBA local/archives/GBA-title-screens VGM --jobs 2
$packs = Get-ChildItem -LiteralPath 'VGM/ZIP/Game Boy Advance' -Filter 'Golden_Sun*.zip'
python scripts/vgmkit verify $packs.FullName
```

## 驱动与音色

- 转换器识别解压后库的 SHA-256，核对 miniGSF 的选曲补丁和全部曲目 ID。音乐及采样均来自所提供的 GSF。转换时没有外部源码、游戏镜像或在线服务依赖。
- 按启动代码搬移常驻 IWRAM，调用包内的初始化、选曲、同步与更新函数。AGFE 的六处 Thumb 分离调用在模拟器内改为跳到原有的 `bx r3`，保留目标和返回地址。原档不受影响。
- 参考 Alchemy 的[初代常驻混音器](https://github.com/PascalPixel/alchemy/blob/66b2ff9e7a1dc554f5c5e074db472598178f96d3/games/tbs/src/system/resident_mixer.s)与[二代常驻混音器](https://github.com/PascalPixel/alchemy/blob/66b2ff9e7a1dc554f5c5e074db472598178f96d3/games/tla/src/system/resident_mixer.s)，在进入混音前按声部计算包络、左右音量、23 位小数采样游标和声部终止。初代采用乘法释放，二代线性释放。实际节拍采用 16777216 / 280896 Hz。
- 参考 [agbplay 的 PCM 通道](https://github.com/ipatix/agbplay/blob/a6032f1b2797e618292216a39811dc32d6f65ea7/src/agbplay/MP2KChnPCM.cpp)。长度为零的乐器从参数生成可重复使用的脉宽调制、锯齿或三角波音色。脉宽调制用整数波形周期拟合一个调制周期，随弯音变速。普通采样直接保留原始有符号 PCM8、起音和循环。
- 一颗 Namco C352 提供 32 个声部，16 位频率寄存器和独立左右音量。每个主声部有两个衰减后的延迟声部，初代最多分配 24 路，二代最多 30 路。初代延迟一帧和五帧，较晚的一层交换声道。二代延迟约三分之二帧和三帧半。参考 [agbplay 的混响实现](https://github.com/ipatix/agbplay/blob/a6032f1b2797e618292216a39811dc32d6f65ea7/src/agbplay/ReverbEffect.cpp)。两层延迟只近似原来的多次反馈。没有录制 FIFO 或整曲混音。
- 用实际轨道地址、等待计数和模式栈找循环，位置接缝选择声部状态最接近的一帧。短曲自然结束。游戏的模拟滤波、饱和和最终量化不包含在 VGM 内。每曲时钟按原乐器最大读取速率选择，面向支持 C352 的软件播放器。VGM 时钟位于 0xDC，0xD6 分频字段为 72，ROM 类型为 0x92，E1 寄存器写入使用大端序。原始 PCM 与合成波表均开启芯片插值。C352 自带音量渐变，极短的起音与原机有所不同。

## 曲序与署名

原 GSF 把多条短曲都标为 99，部分标题与使用场景有出入。两作前 54、94 首依照 Nintendo Music 的[初代曲表](https://nintendowire.com/news/2025/02/10/golden-sun-tracks-now-available-on-nintendo-music/)和[二代曲表](https://musicbrainz.org/release/441d19de-bc52-4a9f-8748-ffa91d8b924e)。其余曲目排在各自末尾，原选曲 ID 留在 GD3 中。

日文曲名和场景还参考[初代音测对照](https://w.atwiki.jp/gamemusicbest100/pages/3739.html)、[二代音测对照](https://w.atwiki.jp/gamemusicbest100/pages/3740.html)、[游戏场景资料](https://goldensunwiki.net/wiki/Music)与[道具事件代码](https://github.com/Coaltergeist/goldensun-decomp/blob/main/src/field/cutscene.c)。两作中 ID 82、84、87、88 的神殿短曲归属是暂定的，附加曲为编辑命名。
