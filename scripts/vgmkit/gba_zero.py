"""Mega Man Zero 1-4 instrument-level MP2K releases for the supplied GSF sets."""

import gc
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
from gba_sappy import ROM, Driver, duration, read_gsf, read_song, trace
from gba_sting import bounds


@dataclass(frozen=True)
class Game:
    name: str
    date: str
    tagger: str
    playlist: str
    patches: str

    @property
    def japanese(self):
        return "ロックマンゼロ" + self.name.removeprefix("Mega Man Zero").strip()


GAMES = {
    "ARZJ": Game(
        "Mega Man Zero", "2002-04-26", "CaitSith2",
        "35b6bb902d019a9da23157ecc5bab33513f0253c58c1c7de64f4747f517cb5b9",
        "da8befcb953439d562d9c3cebc57aafc387f1836e0c956ec69a0f74472278ec5"),
    "A62E": Game(
        "Mega Man Zero 2", "2003-05-02", "CaitSith2",
        "623d62bbc4330e1f6c0edeca4ee515d67f227e2b441df255dc92783ed1f66c66",
        "66e3b05d2c4fb85ea69959ae84bd8687a8cd4af0aa3ee54bddd499dc16dbf4fd"),
    "BZ3J": Game(
        "Mega Man Zero 3", "2004-04-23", "CaitSith2",
        "17b4a2b64c6529565a8e995823998a977398cf8dfbd86fa815b70b9e3f873c04",
        "c7dda9bb5ae21df7b2a324601ba2908187d04616ec3e6b3966bdffbfbfc60a76"),
    "B4ZP": Game(
        "Mega Man Zero 4", "2005-04-21", "marioman",
        "6f88c851bf81a124557d79af6e6c1a146b0a662ea6fe4a26552a40800c052891",
        "31b14c097edc87d5515d0868c4fe195e3bf6fdc3ae578aa9c5f8a89f61711dcf"),
}
DRIVERS = {
    "ARZJ": Driver("ARZJ", 0x082CC614, 1, True),
    "A62E": Driver("A62E", 0x0835EBA8, 2, True),
    # The Zero 3 stub omits the 84-byte ripper preamble.
    "BZ3J": Driver("BZ3J", 0x0839FFFC, 2, True,
                   (0x080FCC0D, 0x080FCC91, 0x080FCC85, 0x080FC5C1)),
    "B4ZP": Driver("B4ZP", 0x088867BC, 2, True),
    "B4ZJ": Driver("B4ZJ", 0x0888263C, 2, True),
}
LIBRARIES = {
    "ARZJ": "053723c70a381dd8cb7a91809d0f545070cf66692ed7aacd98fad508d4f4847b",
    "A62E": "60ab0cbc6c21c2db81fa16bf35bb915e4f1b26822941708b974d7521f4d314a6",
    "BZ3J": "2a1f11ea4e1bfe51a984b591d57ac34e6631985b52350922d81cf21c4d3a94aa",
    "B4ZP": "2290d056f064a5f82f637491068dfd68e9485ae652796f6059fd514af2ebdea6",
    "B4ZJ": "d37beef42c387d0bc2ec3ca3da5d8018aa91d86b05056731d1b3523c13de2940",
}
ARTISTS = {
    "Ippo Yamada": "山田一法",
    "Chicken Mob": "チキン・モブ",
    "Luna Umegaki": "梅垣ルナ",
    "Masaki Suzuki": "鈴木マサキ",
    "Shinichi Itakura": "板倉真一",
    "Tsutomu Kurihara": "栗原務",
    "Makoto Tomozawa": "友澤眞",
    "III": "トリプルアイ",
}


@lru_cache(maxsize=1)
def library(path, code):
    address, rom, _ = read_gsf(path)
    if address != ROM or hashlib.sha256(rom).hexdigest() != LIBRARIES[code]:
        raise ValueError(f"Unexpected {code} library")
    return rom


def tracks(folder, code):
    game = GAMES[code]
    m3u = (folder / "!playlist.m3u").read_bytes()
    if hashlib.sha256(m3u).hexdigest() != game.playlist:
        raise ValueError(f"Unexpected {code} playlist")
    files = [folder / name for name in m3u.decode("ascii").splitlines()]
    if hashlib.sha256(b"".join(f.read_bytes() for f in sorted(files))).hexdigest() != game.patches:
        raise ValueError(f"Altered {code} miniGSF patches or tags")
    rows = json.loads(Path(__file__).with_name("zero_titles.json").read_text("utf8"))[code]
    for mini, (expected, title) in zip(files, rows, strict=True):
        number = mini.stem.partition(" ")[0]
        # Both endings have ID 160. The last patch loads the Japanese ROM.
        region = "B4ZJ" if code == "B4ZP" and number == "33b" else code
        country = {"J": "JPN", "E": "USA", "P": "EUR"}[region[-1]]
        lib = folder / f"AGB-{region}-{country}.gsflib"
        song, tags = read_song(mini, DRIVERS[region], lib.name)
        if song != expected or tags["game"] != game.name:
            raise ValueError(f"Invalid song number in {mini.name}")
        yield lib, region, song, tags, mini.stem, title


def capture(rom, code, song, tags):
    # Guarder Room in Zero 3 carries a 17-second tag for one 1047-frame pass.
    seconds = 45 if (code, song) == ("BZ3J", 161) else duration(tags) * 1.12 + 8
    return trace(DRIVERS[code], rom, song, seconds, stop_on_idle=True)


def convert(task):
    lib, code, song, tags, stem, title = task
    rom = library(lib, code)
    data = capture(rom, code, song, tags)
    # The Unicorn callbacks close over Player. Drop their mapped memory
    # before allocating the next instrument bank in this worker.
    gc.collect()
    limits = bounds(data, not data["positions"][-1])
    vgz, report = gba.encode(rom, data, tags, bounds=limits)
    if report["warnings"] or report["clipped_rates"] or not report["ymz_chips"]:
        raise ValueError(f"Invalid chip capture for {code} {stem}")
    raw = bytearray(gzip.decompress(vgz))
    # At the default device balance libvgm halves each YMZ when a second
    # instance is active. A 32-step header adjustment restores the level.
    if report["ymz_chips"] == 2:
        raw[0x7C] = (raw[0x7C] + 32) & 255
    return stem, code, song, tags, title, raw, report


def notes(code, songs, authors, psg):
    game = GAMES[code]
    lines = [
        "*" * 47,
        "* VGM music package                           *",
        "* http://vgmrips.net/                         *",
        "*" * 47,
        "Game name:           " + game.name,
        "Japanese title:      " + game.name.replace("Mega Man", "Rockman"),
        "System:              Nintendo Game Boy Advance",
        "Sound hardware:      1 or 2 x YMZ280B" + (", DMG" if psg else ""),
        "",
        *textwrap.wrap("Music credits:       " + ", ".join(authors), 47,
                       subsequent_indent=" " * 21),
        "Game developer:      Inti Creates",
        "Game publisher:      Capcom",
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
        f"GSF set by CaitSith2, tagged by {game.tagger}. The {code} title screen matches "
        "the main library. The original numbering and song credits follow the GSF set. "
        "Japanese scene descriptions are editorial.",
        "The MP2K driver controls up to twelve PCM voices. Each YMZ280B plays up to eight "
        "voices using the signed instrument samples and loop points from the source. "
        "The music retains channel panning before the game's mono mix. "
        "The GBA mixer reverb and final quantization are omitted.",
        "Tracks with two chips include a volume adjustment for the device balance "
        "in libvgm. Use a player that supports dual YMZ280B.",
    ]
    if code == "B4ZP":
        paragraphs.append("Tracks 33a and 33b use ID 160 in the European and Japanese "
                          "libraries, respectively. Both endings are included.")
    for paragraph in paragraphs:
        lines.extend(textwrap.wrap(paragraph, 47) + [""])
    return "\r\n".join(lines).encode("ascii")


def package(code, results, cover, tag):
    game = GAMES[code]
    files, songs, artists = {}, [], {}
    any_psg = False
    for stem, region, song, tags, title, raw, report in results:
        psg = any(report["psg_triggers"])
        any_psg |= psg
        chip = ("dual " if report["ymz_chips"] == 2 else "") + "YMZ280B"
        credit = tags["artist"].split(", ")
        artists.update(dict.fromkeys(credit))
        note = f"{region} ID {song}. MP2K on {chip}" + (" + Game Boy DMG." if psg else ".")
        en = tags["title"].replace("Nattle", "Battle").replace("Recpie", "Recipe")
        en = en.replace("Resisitance", "Resistance").replace("ZER0", "ZERO")
        fields = [en, title, game.name, game.japanese,
                  "Nintendo Game Boy Advance", "ゲームボーイアドバンス",
                  tags["artist"], "、".join(ARTISTS[a] for a in credit), game.date,
                  "denjhang", note]
        gd3 = 20 + struct.unpack_from("<I", raw, 20)[0]
        vgm = tag(raw[:gd3], fields)
        files[stem + ".vgm"] = vgm
        songs.append((stem.partition(" ")[0] + " " + en + ".vgz", vgm))
    files[game.name + ".m3u"] = "".join(n + "\r\n" for n in files).encode("ascii")
    files[game.name + ".txt"] = notes(code, songs, artists, any_psg)
    files[game.name + ".png"] = cover
    return files


def build(source, covers, tag, jobs, output):
    with tempfile.TemporaryDirectory() as tmp:
        folder = source
        if source.is_file():
            folder = Path(tmp)
            try:
                subprocess.run(["tar", "-xf", str(source.resolve()), "-C", tmp,
                                "*.gsflib", "!playlist.m3u", "*.minigsf"], check=True)
            except (OSError, subprocess.CalledProcessError) as exc:
                raise ValueError(f"Cannot unpack {source.name} with tar") from exc
        digest = hashlib.sha256((folder / "!playlist.m3u").read_bytes()).hexdigest()
        code = next((c for c, game in GAMES.items() if game.playlist == digest), None)
        if code is None:
            raise ValueError(f"Unknown Mega Man Zero playlist in {source}")
        name = GAMES[code].name
        target = output / "Game Boy Advance" / name
        archive = output / "ZIP" / "Game Boy Advance" / (name.replace(" ", "_") +
                                                       "_(Game_Boy_Advance).zip")
        if target.exists() or archive.exists():
            raise ValueError(f"Output already exists for {name}")
        cover = (covers / (code + ".png")).read_bytes()
        tasks = list(tracks(folder, code))
        if jobs == 1:
            files = package(code, map(convert, tasks), cover, tag)
        else:
            with ProcessPoolExecutor(jobs) as pool:
                files = package(code, pool.map(convert, tasks), cover, tag)
        return target, files, archive


def run(source, covers, output, jobs, tag, release_zip, write_gba_packages):
    if not 1 <= jobs <= 32:
        raise ValueError("--jobs must be between 1 and 32")
    sources = [source]
    if source.is_dir() and not (source / "!playlist.m3u").exists():
        sources = sorted(source.glob("Mega Man Zero*.7z"),
                         key=lambda f: f.name.split(" [", 1)[0])
    if not sources:
        raise ValueError("No Mega Man Zero music sets found")
    prepared = []
    for path in sources:
        folder, files, archive = build(path, covers, tag, jobs, output)
        packed, result = release_zip(files)
        if result != (folder.name + " (Game Boy Advance)", len(files) - 3):
            raise ValueError("Unexpected Mega Man Zero package identity")
        if any(folder == item[0] for item in prepared):
            raise ValueError(f"Duplicate input for {folder.name}")
        prepared.append((folder, files, archive, packed))
    write_gba_packages(prepared)
