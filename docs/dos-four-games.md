# Four DOS soundtracks

The four packs in dos-v1.05 contain 121 tracks, including 102 loops.
Each pack includes a title screen from the game. English names are in the
filenames and the first GD3 fields. The paired fields carry the original
language. Event order can vary with play.

| Game | Tracks | Loops | Source |
| --- | ---: | ---: | --- |
| The Return of the Condor Heroes | 17 | 15 | EAGLE.SND and EAGLE.MID |
| The Deer and the Cauldron | 42 | 39 | MUS scores and SND instrument banks |
| Richman 3 | 22 | 18 | MUSIC.MKF |
| Stardom | 40 | 30 | STARMUSA.MKB |

## Capture and track selection

We ran the games' original DOS music routines in Unicorn and timed the
register writes against the game timers. The following checks use the
source files independently of the capture routines.

### The Return of the Condor Heroes

The opening animation uses the first WAVE resource in EAGLE.SND. The DAC
stream preserves all 131,150 unsigned mono samples at 11,025 Hz. Chien-Hao
Chang is credited for the score. The opening has no separate credit.

The other 16 cues use the Miles SBPRO2.MDI driver. We assigned the voices
to one YMF262, giving the lead and answering melodies priority. All 17,939
notes keep their starting times and held durations. Of the 3,062 notes
using two operators, 2,074 use an alternate patch from SAMPLE.AD in place
of a four-operator patch. The tone can change at these points. The source
check compares timing, patch registers, levels, stereo routing and pitch
changes. It also compares the opening sample stream byte for byte.

### The Deer and the Cauldron

The CARTONV.EXE music routine uses timer divisor 2,048. The independent
check counted 19,316 melodic and 6,579 percussion attacks, 82 pitch
changes and 43 level changes during held notes. Victory, escape and defeat
play once. LU05, LU25B and LU35 use later passes to capture stable loops.

The opening credits do not identify a composer. We found scene calls
for 33 of the 42 available scores. The final nine use descriptive titles.
One dialogue refers to ETS11, for which the game files contain no matching
score and instrument pair.

### Richman 3

SS and RICH3 use a timer divisor of 11,932 and consume ten delay units
per tick. The opening, title and eight map themes retain their fades.
The source check matched 31,097 first-pass attacks. Two cues without
confirmed calls, Emergency and Happy Birthday, close the set.
The [soundtrack listing](https://music-tw.line.me/album/7498307) supplied
the original titles. The pack covers the FM score only.

### Stardom

STAROPEN and STARDOM use a timer divisor of 17,000. Successive interrupts
consume 14, 14, 15 and 14 units. The loops retain that timing phase.
Items 12 and 49 contain the same BARK Records music, included once.
The source check matched 38,446 first-pass attacks. The final six tracks
have descriptive titles because their scene calls remain unconfirmed.

## Verification

Run the checks from the tools directory with Python 3.11 or later. Pass a
local game directory and the corresponding downloaded ZIP. The checkers
read the files without executing the game.

```text
python scripts/vgmkit/dos_condor_check.py "The Return of the Condor Heroes" The_Return_of_the_Condor_Heroes_IBM_PC_OPL3.zip
python scripts/vgmkit/dos_mus_check.py "The Deer and the Cauldron" The_Deer_and_the_Cauldron_IBM_PC_OPL2.zip
python scripts/vgmkit/dos_mkf_check.py "Richman III" Richman_3_IBM_PC_OPL2.zip
python scripts/vgmkit/dos_mkf_check.py Stardom Stardom_IBM_PC_OPL2.zip
python scripts/vgmkit verify --forum Richman_3_IBM_PC_OPL2.zip
```

The MKF checker covers onset times, channels, initial fade activity and
loop replay. It does not check instrument settings or pitch. The forum
check compares the finished files and attachments with the catalog.

The web decoder matched continuous playback at all 363 tested positions
after restarting and advancing to the target. XMPlay with in_vgm 0.52.1
can produce a louder release when seeking into the victory cues on
The Return of the Condor Heroes track 10 and The Deer and the Cauldron
track 08. Play from the start of the track or use the web player for
these comparisons.
