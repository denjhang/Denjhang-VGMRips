"""Instrument-level MP2K capture for the eight supplied Capcom GBA sets."""

import gzip
import hashlib
import json
import struct
import subprocess
import tempfile
import textwrap
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import gba
import package_txt
from gba_sappy import FPS, ROM, Driver, Player, duration, read_gsf, read_song, trace
from gba_sting import bounds


@dataclass(frozen=True)
class Game:
    name: str
    japanese: str
    date: str
    developer: str = "Capcom Production Studio 2"

    @property
    def folder(self):
        return self.name.replace(": ", " - ")


GAMES = {
    "AFFE": Game("Final Fight One", "ファイナルファイト ONE", "2001-05-25",
                 "Capcom, Sun-Tec"),
    "A6ME": Game("Mega Man & Bass", "ロックマン＆フォルテ", "2002-08-10",
                 "Capcom, Klein Computer"),
    "A89E": Game("Mega Man Battle Chip Challenge", "ロックマンエグゼ バトルチップGP",
                 "2003-08-08", "Inti Creates"),
    "AREE": Game("Mega Man Battle Network", "バトルネットワーク ロックマンエグゼ",
                 "2001-03-21"),
    "A3XE": Game("Mega Man Battle Network 3 White", "バトルネットワーク ロックマンエグゼ3",
                 "2002-12-06"),
    "B4WE": Game("Mega Man Battle Network 4: Red Sun",
                 "ロックマンエグゼ4 トーナメント レッドサン", "2003-12-12"),
    "BRBJ": Game("Mega Man Battle Network 5: Team Proto Man",
                 "ロックマンエグゼ5 チーム オブ ブルース", "2004-12-09"),
    "BR5J": Game("Mega Man Battle Network 6: Cybeast Gregar",
                 "ロックマンエグゼ6 電脳獣グレイガ", "2005-11-23"),
}
DRIVERS = {
    "AFFE": Driver("AFFE", 0x0810E528, 1, False),
    "A6ME": Driver("A6ME", 0x0863AB60, 2, False),
    "A89E": Driver("A89E", 0x082352E4, 1, False),
    "AREE": Driver("AREE", 0x087FFFFC, 1, False,
                   (0x0809CB91, 0x0809CC2D, 0x0809CC1D, 0x0809C569)),
    "A3XE": Driver("A3XE", 0x08235350, 2, False),
    "B4WE": Driver("B4WE", 0x080F91C0, 2, False),
    "BRBJ": Driver("BRBJ", 0x0814D284, 1, False,
                   (0x0814D201, 0x0814D285, 0x0814D279, 0x0814D96D)),
    "BR5J": Driver("BR5J", 0x081D57F0, 2, False),
}
SETS = json.loads(Path(__file__).with_name("capcom_titles.json").read_text("utf8"))
ARTISTS = {
    "Yoshihiro Sakaguchi": "坂口由洋",
    "Yoko Shimomura": "下村陽子",
    "Seiko Kobuchi": "小渕世子",
    "Toshio Kajino": "梶野俊夫",
    "Toshihiko Horiyama": "堀山俊彦",
    "Naoshi Mizuta": "水田直志",
    "Akari Kaida": "海田明里",
    "Yusuke Beppu": "別部佑介",
    "Yoshino Aoki": "青木佳乃",
}


class CapcomPlayer(Player):
    def _run(self, addr, arg=0):
        if addr == 0x080583FD:
            # A6ME SoundInit clears two fields in unused, stripped player
            # records whose addresses in the rip are zero.
            self.cpu.mem_map(0, 4096)
        elif addr == 0x0809CB91:
            # AREE copies all of SoundMain to RAM. The mixer starts after
            # the sequencer calls, 0x70 bytes into that copy.
            self.mixer = 0x03005CC0
        elif addr == 0x0814D285:
            # In BRBJ the miniGSF patch changes a MOV immediate. Pass that
            # value in r0 and run the actual song lookup and MPlayStart,
            # stopping just before the stub enters its endless SWI 2 wait.
            from unicorn.arm_const import UC_ARM_REG_PC, UC_ARM_REG_R0
            self.cpu.reg_write(UC_ARM_REG_R0, arg)
            end = 0x0814D2A4
            self.cpu.emu_start(addr + 2, end, count=300_000)
            if self.cpu.reg_read(UC_ARM_REG_PC) != end:
                raise ValueError("BRBJ failed to start a song")
            return
        super()._run(addr, arg)


@lru_cache(maxsize=1)
def library(path, code):
    address, rom, _ = read_gsf(path)
    if address != ROM or hashlib.sha256(rom).hexdigest() != SETS[code]["rom_sha256"]:
        raise ValueError(f"Unexpected {code} library")
    return rom


def tracks(folder, code):
    spec = SETS[code]
    lib = folder / spec["lib"]
    if spec["playlist_sha256"]:
        playlist = (folder / "!playlist.m3u").read_bytes()
        if hashlib.sha256(playlist).hexdigest() != spec["playlist_sha256"]:
            raise ValueError(f"Unexpected {code} playlist")
        files = [folder / name for name in playlist.decode("utf-8-sig").splitlines()]
    else:
        # Battle Network 3 and 6 have numbered filenames and track tags.
        files = sorted(folder.glob("*.minigsf"))
    patches = b"".join(mini.read_bytes() for mini in files)
    if hashlib.sha256(patches).hexdigest() != spec["patches_sha256"]:
        raise ValueError(f"Altered {code} patches or tags")
    for index, (mini, (expected, ja)) in enumerate(zip(files, spec["songs"], strict=True), 1):
        song, tags = read_song(mini, DRIVERS[code], lib.name)
        if song != expected:
            raise ValueError(f"Unexpected {code} song ID in {mini.name}")
        if not spec["playlist_sha256"]:
            number = tags.get("tracknumber", tags.get("track"))
            if int(number) != index or mini.stem != f"{index:02}. " + tags["title"].rstrip("?"):
                raise ValueError(f"Unexpected {code} track name in {mini.name}")
        yield lib, code, song, tags, mini.stem, ja


def capture(rom, code, song, tags):
    seconds = duration(tags) * 1.15 + 10
    return trace(DRIVERS[code], rom, song, seconds, stop_on_idle=True, player_type=CapcomPlayer)


def limits(data, tags):
    # Several EXE6 jingles keep advancing silent wait counters long after
    # the release. Keep the tagged length or eight ticks past the final
    # event, but only when all PCM voices are off and silence is sustained.
    if tags.get("fade") == "1" and data["positions"][-1]:
        voices = {ch: addr for _, ch, addr, *_ in data["pcm"]}
        last = max([0, *(e[0] for e in data["pcm"]), *(e[0] for e in data["psg"])])
        end = max(last + 8, round(duration(tags) * FPS))
        if not any(voices.values()) and end + 120 < len(data["positions"]):
            return None, end
    return bounds(data, not data["positions"][-1])


def convert(task):
    lib, code, song, tags, stem, ja = task
    rom = library(lib, code)
    data = capture(rom, code, song, tags)
    vgz, report = gba.encode(rom, data, tags, bounds=limits(data, tags))
    if report["warnings"] or report["clipped_rates"]:
        raise ValueError(f"Invalid chip capture for {code} {stem}")
    raw = bytearray(gzip.decompress(vgz))
    if report["ymz_chips"] == 2:
        # libvgm halves each of the two YMZ devices at default balance.
        raw[0x7C] = (raw[0x7C] + 32) & 255
    return stem, song, tags, ja, raw, report


def hardware(ymz, psg):
    chips = []
    if ymz:
        chips.append("2 x YMZ280B" if ymz == 2 else "YMZ280B")
    if psg:
        chips.append("Game Boy DMG")
    return " + ".join(chips)


def notes(code, songs, tags, ymz, psg):
    game = GAMES[code]

    def label(key, value):
        return textwrap.wrap((key + ":").ljust(21) + value, 47,
                             subsequent_indent=" " * 21, break_on_hyphens=False)

    lines = [
        "*" * 47,
        "* VGM music package                           *",
        "* http://vgmrips.net/                         *",
        "*" * 47,
        *label("Game name", game.name),
        "System:              Nintendo Game Boy Advance",
        *label("Sound hardware", hardware(ymz, psg)),
        "",
        *label("Music credits", tags["artist"]),
        *label("Game developer", game.developer),
        "Game publisher:      Capcom",
        "Game release date:   " + game.date + " (Japan)",
        "",
        "Package created by:  denjhang",
        "Package version:     1.00",
        "",
        "Music in GSF order",
        *package_txt.song_list(songs),
        "", "", "Notes:", "",
    ]
    source = "Japanese" if code.endswith("J") else "US"
    paragraphs = [
        f"{source} GSF set by {tags['gsfby']}, tagged by {tags['tagger']}. "
        "The original numbering, English titles and credits follow the supplied set. "
        "Japanese track descriptions are editorial translations.",
        "The original MP2K sequencer controls pitch, volume and panning. "
        "YMZ280B plays the individual PCM8 instruments with their sample loops."
        + (" Game Boy DMG plays the PSG parts." if psg else "")
        + " The final mixer reverb and output quantization are omitted.",
        "Loop points follow the repeating track positions and note attacks. "
        "Short cues retain their natural endings.",
    ]
    if ymz == 2:
        paragraphs.append("Tracks that use a second YMZ280B include a volume adjustment "
                          "for the default device balance in libvgm.")
    if code == "BRBJ":
        paragraphs.append("The supplied set is named Team Proto Man and uses library ID "
                          "BRBJ. Its internal cartridge header reads ROCKEXE5_TOC / BRKJ "
                          "(Team Colonel). This package retains the supplied track list.")
    for paragraph in paragraphs:
        lines.extend(textwrap.wrap(paragraph, 47) + [""])
    return "\r\n".join(lines).encode("ascii")


def package(code, results, cover, tag):
    game = GAMES[code]
    files, songs = {}, []
    ymz, psg = 0, False
    for stem, song, tags, ja, raw, report in results:
        dmg = any(report["psg_triggers"])
        chips = hardware(report["ymz_chips"], dmg)
        ymz = max(ymz, report["ymz_chips"])
        psg |= dmg
        credit = tags["artist"]
        fields = [tags["title"], ja, game.name, game.japanese,
                  "Nintendo Game Boy Advance", "ゲームボーイアドバンス",
                  credit, "、".join(ARTISTS[a] for a in credit.split(", ")), game.date,
                  "denjhang", f"{code} ID {song}. MP2K on {chips}. Editorial Japanese title."]
        gd3 = 20 + struct.unpack_from("<I", raw, 20)[0]
        vgm = tag(raw[:gd3], fields)
        files[stem + ".vgm"] = vgm
        songs.append((stem.partition(" ")[0] + " " + tags["title"] + ".vgz", vgm))
    files[game.folder + ".m3u"] = "".join(n + "\r\n" for n in files).encode("ascii")
    files[game.folder + ".txt"] = notes(code, songs, tags, ymz, psg)
    files[game.folder + ".png"] = cover
    return files


def build_one(source, covers, tag, jobs):
    with tempfile.TemporaryDirectory() as tmp:
        folder = source
        if source.is_file():
            folder = Path(tmp)
            try:
                subprocess.run(["tar", "-xf", str(source.resolve()), "-C", tmp], check=True)
            except (OSError, subprocess.CalledProcessError) as exc:
                raise ValueError(f"Cannot unpack {source.name} with tar") from exc
        codes = [c for c in SETS if (folder / SETS[c]["lib"]).is_file()]
        if len(codes) != 1:
            raise ValueError(f"Expected one supported Capcom GSF library in {source}")
        code = codes[0]
        cover = (covers / (code + ".png")).read_bytes()
        tasks = list(tracks(folder, code))
        if jobs == 1:
            files = package(code, map(convert, tasks), cover, tag)
        else:
            with ProcessPoolExecutor(jobs) as pool:
                files = package(code, pool.map(convert, tasks), cover, tag)
        return GAMES[code].folder, files


def build(source, covers, tag, jobs):
    if not 1 <= jobs <= 32:
        raise ValueError("--jobs must be between 1 and 32")
    sources = [source]
    if source.is_dir() and not any(source.glob("*.gsflib")):
        prefixes = tuple(game.folder + sep for game in GAMES.values() for sep in (" [", " ("))
        sources = sorted(p for p in source.glob("*.7z") if p.name.startswith(prefixes))
    if not sources:
        raise ValueError("No supported Capcom GBA sets")
    sets = {}
    for path in sources:
        game, files = build_one(path, covers, tag, jobs)
        if game in sets:
            raise ValueError(f"Duplicate Capcom set for {game}")
        sets[game] = files
    return sets
