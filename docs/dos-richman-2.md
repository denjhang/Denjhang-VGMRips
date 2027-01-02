# Richman 2 for DOS

[Play the 24 tracks](https://denjhang.github.io/Denjhang-VGMRips/#/pack/Richman_2_IBM_PC_OPL2) · [Download the OPL2 pack](https://github.com/denjhang/Denjhang-VGMRips/releases/download/dos-v1.04/Richman_2_IBM_PC_OPL2.zip)

## Music and order

The game credits Nai-Ti Tu (杜迺迪) for the music. The separate logo in SS.MUS has no individual composer credit. The [soundtrack listing](https://music-tw.line.me/album/7498304) supplies the original titles. English titles translate them or describe the scene.

The logo, password chart, opening and title precede the help screen. Monthly statements reuse the help music. RUN.EXE starts the map sequence at A and advances through H before returning to A. The map numbers follow the soundtrack. Comparing the [album durations](https://music.amazon.com.au/albums/B0D9VJ1K1R) and [selection timings](https://store.steampowered.com/app/1649770/) gives 01, 02, 03, 04, 08, 05, 06, 07 in game order. The distinction between 03 and 08 is inferred from duration.

The black market and the bankruptcy auction share a cue. Tracks 17–21 follow the bankruptcy sequence, including the chase and the retry animation. Tracks 22–24 follow a single-player win through the credits. Three short VOC effects play between music cues and are excluded. The title image is an unscaled 320 × 200 DOSBox capture.

## Capture and verification

The capture tool requires Python 3.10 or later, Unicorn 2 and a local DOS game directory. It checks both executable revisions, unpacks the drivers in memory and records port writes to one YM3812. The logo driver reads the RIX stream at offset 71 in SS.MUS. The game driver reads 23 separate RIX files. The game files are required only for capture and source comparison.

```console
python scripts/vgmkit/dos_richman2.py "Richman II" output
python scripts/vgmkit/dos_rix_check.py "Richman II" Richman_2_IBM_PC_OPL2.zip
python scripts/vgmkit/dos_opl.py --json Richman_2_IBM_PC_OPL2.zip
python scripts/vgmkit verify --forum Richman_2_IBM_PC_OPL2.zip
```

Use an empty output directory. Add `--track 19` to capture only the bankruptcy cue. The tool checks every VGM against the catalog before writing it. The three verification commands need only the Python standard library for these files.

Both drivers set a timer divisor of 17,000. Successive interrupts consume 14, 14, 15 and 14 delay units. For the nine looping cues the capture waits for a complete timer phase cycle, checks a second cycle of register writes and retains the initial setup once. The 15 other cues play through their release tails. A loop replay differs from the unrounded interrupt timeline by at most one 44.1 kHz frame in the test.

The source checker compares the timing and voice of all 38,783 first-pass attacks, including 8,124 percussion hits. The files contain 48,032 attacks with the complete repeating sections. The web decoder matched continuous playback at all 72 forward, backward and restart test positions.

XMPlay with in_vgm 0.52.1 preserves the full sound during continuous playback. Its native seek can change the result. On track 19, seeking directly to 11.18 seconds or 13.50 seconds loses the release after the final key-off. Start before 11 seconds to hear the decay.
