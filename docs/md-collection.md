# Mega Drive and 32X releases

## VGMKit 0.8.0

[Release and downloads](https://github.com/denjhang/Denjhang-VGMRips/releases/tag/v0.8.0)

The 32 Mega Drive packages contain 476 tracks. The two 32X packages contain 35 tracks.
Extract each archive separately and open its M3U playlist. The TXT files identify
the game revisions, music sources and capture methods. The PNG files are emulator
captures from those games. Ooparts and Xevious MD use the vertical orientation.

The volume modifier adds headroom on passages near full scale in the 44.1 kHz
playback test. Command streams, DAC data, lengths and loop points match the captures.
Iron Sector Original uses the PSG only. Its unused FM clock was cleared.
Both Iron Sector versions include sector names from the Russian builds.
The Japanese Earthion menu displays the original English track names.
Japanese translations in GD3 are editorial.

Hen Rain's logo is heard in three games. Vigilante Deluxe Arcade and SMS FM
share the opening theme and Continue. Each playlist retains these cues.

### Playback and verification

Use the tools from the same release to check the complete ZIP files.

    python scripts/vgmkit verify --forum Shinobi_MD.zip Earthion.zip

The catalog binds all 11 GD3 fields, full uncompressed VGM hashes and the
original bytes of the playlists, notes and screens. Checks cover waits,
loop positions and sample bank bounds. Tests include one extra loop where
present. VGM Tools compression trials ran on disposable copies.

Some libvgm players advance the command cursor without running the chip cores
during a seek. For libvgm faa326b apply the existing SCSP stream patch first,
then [the MD seek patch](../scripts/vgmkit/patches/libvgm-md-seek.patch).
The latter advances the cores through skipped samples for combinations of
YM2612, Sega PSG and 32X PWM within the first pass. A backward seek starts
from a fresh device state. Seeking long tracks may therefore take longer.
The patched core matched uninterrupted playback in five comparisons per file
at 44.1 kHz. The patch is optional for continuous playback.

| Package | Tracks | Version | Screenshot size |
| --- | ---: | --- | --- |
| Area 88 MD | 22 | 1.01 | 320 × 224 |
| Batman The Movie MD | 14 | 1.01 | 320 × 224 |
| Black Jewel Reborn | 13 | 1.01 | 320 × 224 |
| Bosconian MD | 12 | 1.01 | 256 × 224 |
| Dive On MD | 9 | 1.01 | 320 × 224 |
| Dragon Ball Adventure MD | 28 | 1.01 | 256 × 224 |
| Earthion | 31 | 1.02 | 320 × 224 |
| Elvira MD | 5 | 1.01 | 320 × 224 |
| Fanren Xiuxian Zhuan | 3 | 1.01 | 320 × 224 |
| G-Zero | 3 | 1.01 | 256 × 224 |
| Iron Sector Blackmetal | 30 | 1.01 | 320 × 224 |
| Iron Sector Original | 30 | 1.01 | 320 × 224 |
| Monkey Island MD | 16 | 1.01 | 320 × 224 |
| Ooparts MD | 27 | 1.01 | 224 × 320 |
| Ranma Half Hard Battle | 28 | 1.01 | 320 × 224 |
| River City Ransom MD | 18 | 1.01 | 256 × 224 |
| Shadow Dancer Deluxe | 22 | 1.02 | 320 × 224 |
| Shinobi MD | 10 | 1.01 | 320 × 224 |
| Super C MD | 15 | 1.01 | 256 × 224 |
| The Citadel of Chaos | 6 | 1.01 | 320 × 224 |
| Thunder Cross MD | 10 | 1.01 | 320 × 224 |
| Thunder Force I Arrange | 6 | 1.01 | 320 × 224 |
| Thunder Force I Original | 11 | 1.01 | 320 × 224 |
| Thunder Force II Deluxe | 22 | 1.01 | 256 × 224 |
| Thunder Force MZ-1500 | 4 | 1.01 | 320 × 224 |
| Thunder Force PC-6001 FM | 6 | 1.01 | 320 × 224 |
| Thunder Force PC-6001 PSG | 6 | 1.01 | 320 × 224 |
| Vigilante Deluxe Arcade | 17 | 1.01 | 256 × 224 |
| Vigilante Deluxe SMS FM | 14 | 1.01 | 256 × 224 |
| Vigilante Deluxe SMS PSG | 17 | 1.01 | 256 × 224 |
| Xevious MD | 5 | 1.01 | 224 × 320 |
| Yie Ar Kung Fu MD | 16 | 1.01 | 256 × 224 |
| Aero Fighters 2 32X | 30 | 1.01 | 320 × 224 |
| Xevious 32X | 5 | 1.01 | 320 × 224 |

## Mega Drive follow-up, VGMKit 0.8.1

[Release and downloads](https://github.com/denjhang/Denjhang-VGMRips/releases/tag/md-v1.00)

- Rusty Genesis retains the nine tracks in the original order. During
  inactivity the game can play a cat sound starting at ROM offset 0x12A73C.
  It occurred even when the stage's music sequence was silent. The corrected
  capture isolates the effect queue before the Z80 plays it, preserving music
  percussion and all loop lengths. Track 03 was unaffected.
- Enduro has three music selections in Enhanced mode. The port credits
  Paulo Manrique for the Enhanced edition. See the package notes for the
  developer's description of the music.
- Pitfall! 2600 and River Raid have separate sound effect sets of
  seven and nine entries. The former starts directly in the game, so its
  screenshot is the opening playfield.

All four PNG files are original PicoDrive captures. The previous Rusty
edition remains verifiable with the earlier catalog.
