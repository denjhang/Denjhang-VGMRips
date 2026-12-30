"""Build the single 199-entry Japanese Mother 1+2 playlist from both GSF banks."""

import gc
from collections import Counter

from gba_gsf_sets import Album, Bank, build_set, encode, library
from gba_sappy import Driver, duration, trace
from gba_sting import bounds


GAME = Album(
    "A2UJ", "Mother 1+2", "MOTHER 1＋2", "2003-06-20", "Ape, Pax Softnica, HAL Laboratory",
    "Keiichi Suzuki, Hirokazu Tanaka",
    "4ae25b4d88476a3ad9f71677d97d489de606f34d487e1a790807c78ce3424c44",
    (Bank("A2UJ1", Driver("A2UJ1", 0x08B2BD04, 1, False), "AGB-A2UJ-JPN_m1.gsflib",
          "d5b194e6a35e0e909f18d3db61e70784e91811a2c50dcedde838e938a8b1134d",
          "a54c97cce5e86afe8f30ab1cc98a947324ac44c30df47b80e8b78d1266aa3b92"),
     Bank("A2UJ2", Driver("A2UJ2", 0x08B2BD04, 2, True), "AGB-A2UJ-JPN_m2.gsflib",
          "073a4bac909ae803ad946729b1be09fb4d4d9fe32c7743fd70d6420e6b96b7c1",
          "a30b2191c62b6f85c9b673b85e7011d1bc500e773fe39f741f8f5beebacb3fae")),
    "mother12_titles.json",
    ("Japanese GSF set by unknownfile. Mother tags by Disch, Warpstar and Knurek. "
     "Mother 2 tags by Adam Blake, SonicPanda, Datschge and Knurek. Tracks "
     "101 to 148 use the Mother library. The remaining tracks use the Mother 2 library, "
     "including six bonus entries at the end of the supplied playlist.",
     "Mother 2 also lists music producers Akio Ohmori and Ritsuo Kamimura in the GSF "
     "artist field. The GD3 notes retain that tag.",
     "Game Boy DMG handles the PSG parts. Mother 2 uses the left and right levels "
     "of each sample voice before the original mono mix. Wide slides alternate adjacent "
     "YMZ280B pitch values to follow the changing playback rate without restarting the note."))


def credits(task):
    second = task.bank.key == "A2UJ2"
    name = "Mother 2" if second else "Mother"
    note = f"A2UJ {name} ID {task.song}. MP2K instruments."
    if second:
        note += " Original GSF artist tag: " + task.tags["artist"] + "."
        note += " GBA mixer reverb omitted."
    return GAME.authors, "鈴木慶一、田中宏和", note


def measure(data, task):
    if task.bank.key == "A2UJ1" and task.song == 43:
        # Alert repeats in 110 or 111 VBlanks, shorter than the shared
        # music threshold. Check every track across at least three passes.
        states = data["positions"]
        seen, periods = {}, Counter()
        for frame, state in enumerate(states):
            if state and state in seen and frame - seen[state] > 4:
                periods[frame - seen[state]] += 1
            seen[state] = frame
        period = periods.most_common(1)[0][0] if periods else 0
        if period not in (110, 111) or len(states) < 3 * period:
            raise ValueError("Unexpected MOTHER alert period")
        if not all(s and s in states[i - 2:i + 3]
                   for i, s in enumerate(states[:-period], period)):
            raise ValueError("MOTHER alert has inconsistent track positions")
        first = next(i for i, s in enumerate(states[:-period]) if s == states[i + period])
        return first + 1, first + period + 1
    return bounds(data, not data["positions"][-1])


def convert(task):
    gc.collect()
    rom = library(task.library, task.bank)
    seconds = duration(task.tags) + 7
    if (task.bank.key, task.song) in (("A2UJ1", 21), ("A2UJ2", 25), ("A2UJ2", 146)):
        # Love Dance, Dead-End Chaos Theatre and Tessie Has Been
        # Sighted! need longer runs to compare two complete passes.
        seconds = duration(task.tags) * 2.1 + 20
    data = trace(task.bank.driver, rom, task.song, seconds, stop_on_idle=True)
    return encode(task, data, measure(data, task))


def build(source, covers, tag, jobs):
    return build_set(source, covers, tag, jobs, (GAME,), convert, credits)
