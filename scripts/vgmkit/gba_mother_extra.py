"""The eight additional selections in the supplied A3UJ HQ GSF set."""

import hashlib
import subprocess
import tempfile
import textwrap
from pathlib import Path

import gba_mother as mother
import gba_sappy as s
from package_txt import song_list


GAME = "Mother 3 (Additional Tracks)"
LIB_SHA = "a3e2742748c46f58c31181b3b2c7375b6f1be9528e140d792819bff77f954d87"
MINI_SHA = "fda6ae1975ec373de81001b387e1c02e4369a8fe4a9beeef47cd27ef6b4a419b"
TITLES = {
    1024: "プレゼントボックス1", 1025: "プレゼントボックス2",
    1026: "プレゼントボックス3", 1027: "プレゼントボックス4",
    830: "着信音", 436: "ちょっとがんばれ！（別バージョン）",
    392: "そして…ストップ！（別バージョン）", 730: "曲名不明のジングル",
}


def tracks(folder):
    found = {}
    digest = hashlib.sha256()
    for path in sorted(folder.glob("*.minigsf")):
        dest, patch, tags = s.read_gsf(path)
        song = int.from_bytes(patch, "little")
        if song not in TITLES:
            continue
        if (dest != 0x09B448E4 or len(patch) != 2 or tags["_lib"] != mother.LIBRARY
                or song in found or tags["title"] != path.stem[4:]):
            raise ValueError(f"Unexpected A3UJ HQ selector {path.name}")
        digest.update(path.read_bytes())
        found[song] = path.stem, song, tags, TITLES[song]
    if digest.hexdigest() != MINI_SHA or found.keys() != TITLES.keys():
        raise ValueError("Missing or modified A3UJ HQ selections")
    return [found[i] for i in TITLES]


def notes(songs):
    lines = [
        "*" * 47, "* VGM music package                           *",
        "* http://vgmrips.net/                         *", "*" * 47,
        "Game name:           Mother 3",
        "System:              Nintendo Game Boy Advance",
        "Sound hardware:      YMZ280B, Game Boy DMG",
        "Music author:        Shogo Sakai",
        "Game developer:      Brownie Brown, HAL Laboratory",
        "Game publisher:      Nintendo",
        "Game release date:   2006-04-20 (Japan)",
        "", "Package created by:  denjhang", "Package version:     1.00",
        "", "Additional tracks in GSF number order", *song_list(songs), "", "", "Notes:", "",
    ]
    for paragraph in (
        "These eight song IDs are exclusive to the HQ Sound Mixing Hack selection "
        "when compared with the 276-track GSF playlist. English tags by Scott Rob Rubin. "
        "The supplied set labels the last cue Unknown Jingle.",
        "The HQ library provides the sequence and instruments. The unmodified set supplies "
        "the MP2K driver code used to follow voice state before summing the channels. "
        "The final HQ mixer is omitted. Japanese track titles are editorial.",
    ):
        lines.extend(textwrap.wrap(paragraph, 47) + [""])
    return "\r\n".join(lines).encode("ascii")


def build(source, covers, tag, jobs):
    if not 1 <= jobs <= 32:
        raise ValueError("--jobs must be between 1 and 32")
    with tempfile.TemporaryDirectory() as tmp:
        folders = []
        for mask, subdir in (("Mother 3 (2006-04-20)*.7z", "original"),
                             ("Mother 3 (HQ Sound Mixing Hack)*.7z", "extra")):
            archives = list(source.glob(mask))
            if len(archives) != 1:
                raise ValueError("Provide a directory containing both Mother 3 GSF archives")
            folder = Path(tmp) / subdir
            folder.mkdir()
            members = [mother.LIBRARY]
            if subdir == "extra":
                members.append("*.minigsf")
            subprocess.run(["tar", "-xf", str(archives[0].resolve()), "-C", str(folder),
                            *members], check=True)
            folders.append(folder)
        original, extra = folders
        rom = mother.library(original / mother.LIBRARY)
        addr, hq, _ = s.read_gsf(extra / mother.LIBRARY)
        if addr != s.ROM or hashlib.sha256(hq).hexdigest() != LIB_SHA:
            raise ValueError("Unexpected A3UJ HQ sound library")
        # The patched mixer no longer writes the MP2K left/right fields.
        # Use the standard driver's code in memory. Do not change the HQ
        # song table, track streams, instrument bank or source files.
        image = hq[:0x8EC00] + rom[0x8EC00:0x90F00] + hq[0x90F00:]
        results = (mother.convert_song(image, *task) for task in tracks(extra))
        cover = (covers / "A3UJ.png").read_bytes()
        return mother.package(results, cover, tag, game=GAME, text=notes)
