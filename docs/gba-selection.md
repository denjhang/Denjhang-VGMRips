# GBA 选集

选集涵盖 34 份主歌单，共 1937 条。另有 255 条标题变奏、233 条音效和 8 条《MOTHER 3》补充曲，合计 37 包、2433 条。主歌单保留各原包中的短曲、环境音和附加曲。两份合辑《最终幻想 I＆II》和《MOTHER 1＋2》各占一份歌单。

| 作品 | 主包条目 | 命令 | 说明 |
|---|---:|---|---|
| 黄金太阳、黄金太阳 失落的时代 | 58、110 | `gba-golden` | [Camelot 和 Namco C352](golden.md) |
| 约束之地、公主同盟 | 37、58 | `gba-sting` | [Sting](sting.md) |
| 魔法假期 | 40 | `gba-vacation` | [另有 233 条音效](vacation.md) |
| 恶魔城 晓月圆舞曲、月之轮回、白夜协奏曲 | 30、20、31 | `gba-castlevania` | [原声曲序和采样](castlevania.md) |
| Iridion 3D | 22 | `gba-iridion3d` | [早期 GAX 驱动](iridion3d.md) |
| Iridion II | 27 | `gba-iridion` | [另有 255 条标题变奏](iridion.md) |
| 洛克人 Zero 1–4 | 28、39、40、35 | `gba-zero` | [四作歌单](zero.md) |
| MOTHER 3 | 276 | `gba-mother`、`gba-mother-extra` | [另有 8 条补充曲](mother.md) |
| MOTHER 1＋2 | 199 | `gba-mother12` | [两套声音库](mother12.md) |
| 宝可梦不可思议迷宫 赤之救助队 | 91 | `gba-rescue` | [含环境音](rescue.md) |
| 最终幻想战略版 Advance | 47 | `gba-ffta` | [美日合辑](ffta.md) |
| 最终幻想 I＆II、IV、V、VI Advance | 62、58、67、77 | `gba-ff` | [四份原歌单](ff.md) |
| 洛克人＆佛鲁迪、洛克人 EXE 战斗芯片锦标赛 | 28、16 | `gba-capcom` | [Capcom](capcom.md) |
| 洛克人 EXE 1、3、4、5、6 | 22、36、34、35、37 | `gba-capcom` | [按提供的版本整理](capcom.md) |
| 快打旋风 One | 19 | `gba-capcom` | [Capcom](capcom.md) |
| 宝可梦 蓝宝石、叶绿、绿宝石、弹珠台 | 118、86、16、38 | `gba-pokemon` | [绿宝石仅含源包所列新增曲](pokemon.md) |

## 目录与核验

完成所有曲包后，运行 `python scripts/vgmkit gba-selection VGM`。工具会验证 37 份正式包，逐曲比较 VGZ 解压内容与独立 VGM，检查附件和歌单顺序，最后在 `VGM/Game Boy Advance` 写入 `GBA Selection.m3u`。已有的 936 条歌单可直接扩充，手动改过的歌单不会被覆盖。前 936 条顺序不变，新增 1001 条放在后面。三份补充包各自使用独立歌单。

本地库共有 40 份 7z。《Iridion II》未标注版的 27 个歌曲地址全部包含在已标注版中。《MOTHER 3》两版共有 273 个选曲编号，补充包只取 HQ 版多出的 8 个编号。其余 36 份归档中包括此前单独制作的《新约·圣剑传说》和三作《铸剑物语》，这四作不重复加入选集。

工作目录 `VGM/Game Boy Advance` 下每个游戏目录都有独立 VGM、M3U、TXT 和 PNG。压缩包在 `VGM/ZIP/Game Boy Advance`，各包含平铺的 VGZ、对应歌单和相同的 TXT、PNG。使用支持这些芯片的播放器，部分精简构建没有启用 C352。

各转换命令的第一个参数是本地 GSF 来源，第二个参数为按游戏代码存放的标题图目录，第三个参数为输出位置。单套 7z 的选择和曲序差异见表中说明。示例使用支持 7z 的 tar 和 Unicorn 2.1.4。新增 19 套的[标题图来源](gba-covers.md)按版本列出。

```powershell
python scripts/vgmkit gba-golden local/roms/GBA local/archives/GBA-title-screens VGM --jobs 2
$files = Get-ChildItem -LiteralPath 'VGM/ZIP/Game Boy Advance' -Filter 'Golden_Sun*.zip'
python scripts/vgmkit verify $files.FullName
```

各包保留驱动给出的采样、触发和包络，使用目标芯片能表达的音高、音量和声像。选择芯片时分别考虑实际并发数、音区、采样长度及循环形式。C352 支持 32 路，适合在同一份采样库上为每个原始声部加入延迟。YMZ280B 每颗支持 8 路，在单曲中启用第二颗时可达 16 路。GBA 硬件 PSG 则单独映射到 Game Boy DMG。工具不产生 WAV，也不需要预先把整曲混成音频。

曲名和顺序优先保留已有标注。两作《黄金太阳》按公开曲表补全，《魔法假期》的场景对应采用编辑推定。每套曲包的细节以同名 TXT 和各自的说明页为准。
