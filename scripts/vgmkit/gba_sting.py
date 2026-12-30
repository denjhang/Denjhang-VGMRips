"""Build the two Sting GBA music packs from the original Japanese GSF sets."""

import gc
import gzip
import hashlib
import json
import struct
import subprocess
import tempfile
import textwrap
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import gba
import package_txt
from gba_sappy import ROM, Driver, duration, read_gsf, read_song, trace


@dataclass(frozen=True)
class Game:
    driver: Driver
    name: str
    japanese: str
    date: str
    tagger: str
    rom_hash: str
    playlist_hash: str
    endings: tuple[int, ...]

    @property
    def folder(self):
        return self.name.replace(": ", " - ")


GAMES = {
    "BREJ": Game(
        Driver("BREJ", 0x0825CF58, 2, True),
        "Riviera: The Promised Land", "Riviera ～約束の地リヴィエラ～",
        "2004-11-25", "Yeloazndevil",
        "a2618874ab028ae4003aa51eda3b47761a5d5bd7d4ce2ab6fc3295ab2f80a5df",
        "dc92096c8769b5b350caa1e74c79790f3d07d44d4c2df8112064c17a3a02ea12",
        (30,)),
    "BYUJ": Game(
        Driver("BYUJ", 0x081CC2BC, 2, True),
        "Yggdra Union: We'll Never Fight Alone", "ユグドラ・ユニオン",
        "2006-03-23", "Deathless",
        "72f01cabeef161a2868edbe116236a21c1b1981faf2850453023bcc66caa59fe",
        "7e103f119091fd64799099cef0b537105c90e6b5a862229410a7848fea72d54b",
        (30, 32, 31, 44, 45, 46, 47, 223)),
}
ARTISTS = {
    "MA": ("Minako Adachi", "足立美奈子"),
    "SH": ("Shigeki Hayashi", "林茂樹"),
    "both": ("Minako Adachi, Shigeki Hayashi", "足立美奈子、林茂樹"),
}


@lru_cache(maxsize=1)
def library(path, code):
    base, rom, _ = read_gsf(path)
    if base != ROM or hashlib.sha256(rom).hexdigest() != GAMES[code].rom_hash:
        raise ValueError(f"Unexpected {code} library")
    return rom


def tracks(folder, code):
    game = GAMES[code]
    lib = folder / f"AGB-{code}-JPN.gsflib"
    playlist = (folder / "!playlist.m3u").read_bytes()
    if hashlib.sha256(playlist).hexdigest() != game.playlist_hash:
        raise ValueError(f"Expected the complete original {code} playlist")
    rows = json.loads(Path(__file__).with_name("sting_titles.json").read_text("utf8"))[code]
    for name, (expected, title, artist) in zip(playlist.decode("ascii").splitlines(), rows,
                                               strict=True):
        mini = folder / name
        song, tags = read_song(mini, game.driver, lib.name)
        if (song != expected or tags["title"].replace(": ", " - ") != mini.stem[3:]
                or tags["game"] != game.name or duration(tags) > 180):
            raise ValueError(f"Invalid {code} song patch or title in {name}")
        yield lib, code, song, tags, mini.stem, title, artist


def bounds(data, ending):
    """Normalize variable-length GSF tags to two measured sequences for the seam test."""
    positions = data["positions"]
    if ending:
        if positions[-1]:
            raise ValueError("The MP2K sequence has not finished")
        return None, len(positions)
    past, distances = {}, Counter()
    for frame, state in enumerate(positions):
        if state and state in past and frame - past[state] > 120:
            distances[frame - past[state]] += 1
        past[state] = frame
    if not distances or not positions[-1]:
        raise ValueError("Missing MP2K loop")
    period = distances.most_common(1)[0][0]
    first = next(i for i, state in enumerate(positions[:-period])
                 if state and state == positions[i + period])
    # The shared loop finder checks track PCs and note attacks over two
    # passes, then aligns the seam with the closest physical voice state.
    end = first + period * 2
    window = dict(data, positions=positions[:end])
    start, stop = gba.loop_frames(window)
    if start is None or abs(stop - start - period) > 1:
        raise ValueError("Unconfirmed MP2K loop")
    return start, stop


def capture(rom, code, song, tags):
    seconds = duration(tags) * 1.1 + 8
    # These tags cover only an intro or a single pass. Two cues sustain
    # a looping tail long after their tag would start fading it out.
    if code == "BYUJ" and song in (43, 48, 49, 50):
        seconds = max(45, duration(tags) * 2.25 + 10)
    return trace(GAMES[code].driver, rom, song, seconds, stop_on_idle=True)


def convert(task):
    lib, code, song, tags, stem, title, artist = task
    rom = library(lib, code)
    data = capture(rom, code, song, tags)
    # The Unicorn callbacks close over Player. Drop their mapped memory
    # before allocating the next instrument bank in this worker.
    gc.collect()
    limits = bounds(data, song in GAMES[code].endings)
    vgz, report = gba.encode(rom, data, tags, bounds=limits)
    if report["warnings"] or report["clipped_rates"] or report["ymz_chips"] != 1:
        raise ValueError(f"Unexpected chip configuration for {code} {stem}")
    return stem, song, tags["title"], title, artist, gzip.decompress(vgz), report


def notes(code, songs):
    game = GAMES[code]
    lines = [
        "*" * 47,
        "* VGM music package                           *",
        "* http://vgmrips.net/                         *",
        "*" * 47,
        *textwrap.wrap("Game name:           " + game.name, 47,
                       subsequent_indent=" " * 21, break_on_hyphens=False),
        "System:              Nintendo Game Boy Advance",
        "Sound hardware:      YMZ280B, Game Boy DMG",
        "",
        "Music authors:       Minako Adachi,",
        "                     Shigeki Hayashi",
        "Game developer:      Sting",
        "Game publisher:      Sting",
        "Game release date:   " + game.date + " (Japan)",
        "",
        "Package created by:  denjhang",
        "Package version:     1.00",
        "",
        "Music in GSF playlist order",
        *package_txt.song_list(songs),
        "", "", "Notes:", "",
    ]
    paragraphs = [
        f"Japanese GSF set by CaitSith2, tagged by {game.tagger}. Track numbers and English "
        "titles follow that set. The cover shows the Japanese title screen.",
        "The original MP2K driver runs the sequence. YMZ280B plays the individual PCM8 "
        "instruments using the stereo levels available before the game's mono mix. "
        "The Game Boy DMG chip handles the PSG parts.",
        "Loop points follow the repeating track positions and note attacks. "
        "Songs that stop on their own keep their natural endings.",
    ]
    if code == "BYUJ":
        paragraphs += [
            "Battle themes use the tempo in the GSF set. Tracks 45 and 46 include "
            "the low sustained part that loops after the initial phrase.",
            "Track 58 keeps the GSF title Battle Medley. ID 223 contains a three-second "
            "cue. Its credit follows the collective credit in the GSF set.",
        ]
    else:
        paragraphs.append("Self-Discipline is track 15 here and track 37 on the GBA "
                          "soundtrack disc. It keeps its position in the source playlist.")
    for paragraph in paragraphs:
        lines.extend(textwrap.wrap(paragraph, 47) + [""])
    return "\r\n".join(lines).encode("ascii")


def package(code, results, cover, tag):
    game = GAMES[code]
    files, songs = {}, []
    for stem, song, en, ja, artist, raw, report in results:
        chip = "YMZ280B" + (" + Game Boy DMG" if any(report["psg_triggers"]) else "")
        note = f"{code} ID {song}. MP2K on {chip}."
        if code == "BYUJ" and song == 223:
            note += " Short GSF cue. Title and collective credit retained from the source."
        fields = [en, ja, game.name, game.japanese,
                  "Nintendo Game Boy Advance", "ゲームボーイアドバンス",
                  *ARTISTS[artist], game.date, "denjhang", note]
        gd3 = 20 + struct.unpack_from("<I", raw, 20)[0]
        vgm = tag(raw[:gd3], fields)
        files[stem + ".vgm"] = vgm
        songs.append((stem[:3] + en + ".vgz", vgm))
    files[game.folder + ".m3u"] = "".join(n + "\r\n" for n in files).encode("ascii")
    files[game.folder + ".txt"] = notes(code, songs)
    files[game.folder + ".png"] = cover
    return files


def build(source, covers, tag, jobs):
    with tempfile.TemporaryDirectory() as tmp:
        folder = source
        if source.is_file():
            folder = Path(tmp)
            try:
                subprocess.run(["tar", "-xf", str(source.resolve()), "-C", tmp,
                                "*.gsflib", "!playlist.m3u", "*.minigsf"], check=True)
            except (OSError, subprocess.CalledProcessError) as exc:
                raise ValueError(f"Cannot unpack {source.name} with tar") from exc
        codes = [c for c in GAMES if (folder / f"AGB-{c}-JPN.gsflib").is_file()]
        if len(codes) != 1:
            raise ValueError(f"Expected one BREJ or BYUJ library in {source}")
        code = codes[0]
        cover = (covers / (code + ".png")).read_bytes()
        tasks = list(tracks(folder, code))
        if jobs == 1:
            files = package(code, map(convert, tasks), cover, tag)
        else:
            with ProcessPoolExecutor(jobs) as pool:
                files = package(code, pool.map(convert, tasks), cover, tag)
        return GAMES[code].folder, files


def run(source, covers, output, jobs, tag, release_zip, write_gba_packages):
    if not 1 <= jobs <= 32:
        raise ValueError("--jobs must be between 1 and 32")
    sources = [source]
    if source.is_dir() and not (source / "!playlist.m3u").exists():
        sources = [p for prefix in ("Riviera", "Yggdra Union")
                   for p in sorted(source.glob(prefix + "*.7z"))]
    if not sources:
        raise ValueError("No Sting GBA music sets found")
    prepared = []
    for path in sources:
        name, files = build(path, covers, tag, jobs)
        folder = output / "Game Boy Advance" / name
        archive_name = (name + " (Game Boy Advance)").replace(" ", "_") + ".zip"
        archive = output / "ZIP" / "Game Boy Advance" / archive_name
        if folder.exists() or archive.exists() or any(p[0] == folder for p in prepared):
            raise ValueError(f"Output already exists for {name}")
        packed, result = release_zip(files)
        if result != (name + " (Game Boy Advance)", len(files) - 3):
            raise ValueError("Unexpected Sting package identity")
        prepared.append((folder, files, archive, packed))
    write_gba_packages(prepared)
