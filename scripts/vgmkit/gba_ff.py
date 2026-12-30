"""Instrument-based GBA conversion for the supplied Final Fantasy GSF sets."""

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
import gba_sappy as s
from gba_castlevania import boundaries, pitch_bank
from gba_ffta import FftaPlayer
from package_txt import song_list


@dataclass(frozen=True)
class Game:
    name: str
    japanese: str
    release: str
    library: str
    playlist: str
    patches: str
    driver: s.Driver


GAMES = {
    "BFFE": Game(
        "Final Fantasy I & II - Dawn of Souls", "ファイナルファンタジーI・II アドバンス",
        "2004-07-29",
        "5fc499fe862d6fb67bff5a50e529303a1809b1b48c04e34b7a8bf86f94725010",
        "97b66332f7083158550fb8669210a57d2d0e1af586170edbb9b46052f3777330",
        "af257dfb11269632c093e71abdbeb7d665bc223eec231b544581c4a159a00898",
        s.Driver("BFFE", 0x08183438, 2, False,
                 (0x08187C89, 0x08187D39, 0x08186FD9, 0x0818762D))),
    "BZ4J": Game(
        "Final Fantasy IV Advance", "ファイナルファンタジーIV アドバンス",
        "2005-12-12",
        "0a8cad083280ec79d0266035c4d5972cb457c5578443ab19394ec1acb698b865",
        "69e76fd072e2126bf7faf322e1cdf2c185b23bf1883d5102966b5a2a89b7de9d",
        "dccbcc16f6fe93ef42bd9be36fba07963cd3b77ed93b920a0690f44d579e213c",
        s.Driver("BZ4J", 0x08717F54, 1, False,
                 (0x080BA83D, 0x080BA8C1, 0x080BA8B5, 0x080BA1E1))),
    "BZ5J": Game(
        "Final Fantasy V Advance", "ファイナルファンタジーV アドバンス",
        "2006-10-12",
        "b9beab5f8f38565f3f0c9cfa2f7108de181fc20d3838630c451cf8074bec5b4d",
        "deb9dbc859dc8024646e9a3f99d657abfcbcfbd92d93871436ea2583d34895e8",
        "73e7ae5359d180d63ade7ef94678cf5a25b8416d93a8040dd5beeecf3c44dae7",
        s.Driver("BZ5J", 0x0872D5F4, 2, False,
                 (0x08100D2D, 0x08100DB1, 0x08100DA5, 0x081006D1))),
    "BZ6J": Game(
        "Final Fantasy VI Advance", "ファイナルファンタジーVI アドバンス",
        "2006-11-30",
        "a9cdb75a8d7a40c5fac929fb53ef4a9a98b58a74da1b28a2b121f0d5410d03c1",
        "4ffe4bf51e2ec536a0d520b68132b087b8228bf067c29f9266b29fa3592a7ab8",
        "da88f7f96bc7b90cceb2e983e65782230d7749ab4d59ee33712c8c2539a3c7be",
        s.Driver("BZ6J", 0x080989DC, 2, False,
                 (0x08133AA1, 0x08133B25, 0x08133B19, 0x08133445))),
}
AUTHORS = {"Nobuo Uematsu": "植松伸夫", "Tsuyoshi Sekito": "関戸剛", "Ryoue Takagi": "高木了慧"}
# Preserve the GSF IDs. Repair one possessive, a truncated character name
# and the unnamed file between Blackjack and Mog in the supplied playlist.
CORRECTIONS = {
    ("BZ5J", "120"): "The Dragon Spreads its Wings",
    ("BZ6J", "204"): "Forever Rachel",
    ("BZ6J", "216"): "What? 2",
}


def signed_divide(n, d):
    """GBA BIOS Div truncates toward zero, with a signed remainder in r1."""
    n, d = ((x ^ 0x80000000) - 0x80000000 for x in (n, d))
    q = abs(n) // abs(d)
    if (n < 0) != (d < 0):
        q = -q
    return q & 0xFFFFFFFF, (n - q * d) & 0xFFFFFFFF, abs(q)


class Player(FftaPlayer):
    def _bios(self, cpu, number, user):
        from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R3, UC_ARM_REG_PC
        call = cpu.mem_read(cpu.reg_read(UC_ARM_REG_PC) - 2, 1)[0]
        if number == 2 and call == 6:
            outputs = signed_divide(cpu.reg_read(UC_ARM_REG_R0), cpu.reg_read(UC_ARM_REG_R1))
            for reg, value in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R3), outputs):
                cpu.reg_write(reg, value)
            return
        super()._bios(cpu, number, user)

    def _run(self, addr, arg=0):
        # The complete driver image and every miniGSF patch are pinned.
        # Stop at the return address without single-stepping the PCM mixer.
        from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_R0, UC_ARM_REG_PC
        u = self.cpu
        end = 0x0203FF00
        u.reg_write(UC_ARM_REG_R0, arg)
        u.reg_write(UC_ARM_REG_LR, end | 1)
        u.emu_start(addr, end)
        if u.reg_read(UC_ARM_REG_PC) != end:
            raise ValueError("Unexpected MP2K return address")


@lru_cache(maxsize=1)
def library(lib):
    addr, rom, _ = s.read_gsf(lib)
    digest = hashlib.sha256(rom).hexdigest()
    if addr == s.ROM:
        for code, game in GAMES.items():
            if digest == game.library:
                return code, rom
    raise ValueError("Unsupported Final Fantasy GSF library")


def tracks(lib):
    code, _ = library(lib)
    game = GAMES[code]
    m3u = (lib.parent / "!playlist.m3u").read_bytes()
    if hashlib.sha256(m3u).hexdigest() != game.playlist:
        raise ValueError("Unexpected " + code + " playlist")
    files = [lib.parent / name for name in m3u.decode("ascii").splitlines()]
    if hashlib.sha256(b"".join(f.read_bytes() for f in files)).hexdigest() != game.patches:
        raise ValueError("Unexpected " + code + " miniGSF patches or titles")
    titles = json.loads(Path(__file__).with_name("ff_titles.json").read_text("utf8"))[code]
    result = []
    for mini, ja in zip(files, titles, strict=True):
        song, tags = s.read_song(mini, game.driver, lib.name)
        stem = mini.stem
        number = stem.split(" ", 1)[0]
        title = CORRECTIONS.get((code, number))
        if title:
            stem = number + " " + title.replace("?", "")
            tags["title"] = title
        result.append((lib, song, tags, stem, ja))
    return result


def limits(code, song, data):
    if code == "BZ6J" and song in (65, 66):
        # Both opening opera cues wait for a scene change after all voices
        # have released. Keep the tails, even if they outlast the GSF tag.
        release = data["pcm"][-1][0]
        active = {}
        for _, ch, addr, *_ in data["pcm"]:
            if addr != -1:
                active[ch] = bool(addr)
        if (any(active.values()) or data["psg"][-1][0] > release
                or len(data["positions"]) < release + 120):
            raise ValueError("Unexpected BZ6J overture ending")
        return None, release + 8
    if (code, song) != ("BZ6J", 87):
        return boundaries(code, song, data)
    # Phantom Train #1 repeats after 90 frames, below the shared detector's
    # minimum. Two passes restore the alternating physical channel allocation.
    # Retain the first pass as the introduction so the previous tail is live.
    states = data["positions"]

    def events(start):
        return [(t - start, *ev) for t, *ev in data["pcm"] if start <= t < start + 180]

    if (len(states) < 456 or states[96:276] != states[276:456]
            or not events(96) or events(96) != events(276)
            or any(t >= 96 for t, *_ in data["psg"])):
        raise ValueError("Unexpected BZ6J Phantom Train loop")
    return 96, 276


def convert(task):
    lib, song, tags, stem, ja = task
    code, rom = library(lib)
    try:
        data = s.trace(GAMES[code].driver, rom, song, s.duration(tags) * 1.065 + 3,
                       stop_on_idle=True, player_type=Player)
    finally:
        gc.collect()
    bounds = limits(code, song, data)
    for adapt in (False, True):
        bank, adjusted = pitch_bank(rom, data, bounds[1], adapt_clock=adapt)
        vgz, report = gba.encode(bank, adjusted, tags, bounds=bounds)
        if report["max_pitch_error_cents"] <= 25 and not report["clipped_rates"]:
            break
    if report["warnings"] or report["clipped_rates"]:
        raise ValueError(f"Unrepresentable {code} events in {stem}")
    return song, tags, stem, ja, vgz, report["ymz_chips"]


def notes(code, songs):
    game = GAMES[code]
    artists = ["Nobuo Uematsu"]
    if code in ("BFFE", "BZ4J"):
        artists.append("Ryoue Takagi")
    if code == "BFFE":
        artists.append("Tsuyoshi Sekito")
    credits = {
        "BFFE": "US GSF set by CaitSith2, tagged by Kilu.",
        "BZ4J": "Japanese GSF set and tags by CaitSith2.",
        "BZ5J": "Japanese GSF set by CaitSith2, tagged by CaitSith2 and Knurek.",
        "BZ6J": "Japanese GSF set by Saptapper, tagged by Sir-Sabin.",
    }
    publisher = "Nintendo" if code == "BZ4J" else "Square Enix"
    lines = [
        "*" * 47,
        "* VGM music package                           *",
        "* http://vgmrips.net/                         *",
        "*" * 47,
        *textwrap.wrap("Game name:           " + game.name, 47, subsequent_indent=" " * 21),
        "System:              Nintendo Game Boy Advance",
        "Sound hardware:      Dual YMZ280B, Game Boy DMG",
        "",
        *textwrap.wrap("Music credits:       " + ", ".join(artists), 47, subsequent_indent=" " * 21),
        "Game developer:      Square, Tose",
        "Game publisher:      " + publisher,
        "First release:       " + game.release,
        "",
        "Package created by:  denjhang",
        "Package version:     1.00",
        "",
        "Music in GSF playlist order",
        *song_list(songs), "", "", "Notes:", "",
    ]
    paragraphs = [
        credits[code] + " The image shows the corresponding title screen.",
        "Numbering, English titles and music credits follow the supplied GSF set. "
        "Japanese names refer to the corresponding Square Enix soundtrack titles. "
        "Part numbers and additional cues follow the GBA playlist.",
    ]
    if code == "BFFE":
        paragraphs.append("000 is the shared title screen. 101-134 cover Final Fantasy I, "
                          "and 201-227 cover Final Fantasy II.")
    if code == "BZ6J":
        paragraphs.append("The Square Enix track list supplies the full titles for "
                          "204 Forever Rachel and 216 What? 2. In the GSF set, 216 has "
                          "only the number as its filename and '??' as its title.")
    paragraphs.append("The MP2K driver controls nine independent PCM voices and the PSG. "
                      "The YMZ280B chips play the instrument samples and their original loops. "
                      "Low notes use integer interpolation for finer tuning. Game Boy DMG "
                      "plays the PSG writes. The final mixer and analog filtering are omitted.")
    for para in paragraphs:
        lines.extend(textwrap.wrap(para, 47) + [""])
    return "\r\n".join(lines).encode("ascii")


def package(code, results, cover, tag):
    game = GAMES[code]
    files, songs = {}, []
    for song, tags, stem, ja, packed, chips in results:
        raw = bytearray(gzip.decompress(packed))
        if chips == 2:
            # Compensate for the player's 6 dB reduction on dual-chip files.
            raw[0x7C] = (raw[0x7C] + 32) & 255
        artist = tags["artist"]
        names = "、".join(AUTHORS[a] for a in artist.split(", "))
        comment = f"{code} song {song}. MP2K instrument conversion."
        fields = [tags["title"], ja, game.name, game.japanese, "Nintendo Game Boy Advance",
                  "ゲームボーイアドバンス", artist, names, game.release, "denjhang", comment]
        gd3 = 20 + struct.unpack_from("<I", raw, 20)[0]
        vgm = tag(raw[:gd3], fields)
        files[stem + ".vgm"] = vgm
        number = stem.split(" ", 1)[0]
        songs.append((number + " " + tags["title"] + ".vgz", vgm))
    files[game.name + ".m3u"] = "".join(n + "\r\n" for n in files).encode("ascii")
    files[game.name + ".txt"] = notes(code, songs)
    files[game.name + ".png"] = cover
    return files


def build(source, covers, tag, jobs):
    if not 1 <= jobs <= 32:
        raise ValueError("--jobs must be between 1 and 32")
    sources = [source]
    if source.is_dir() and not any(source.glob("*.gsflib")):
        sources = [p for game in GAMES.values() for p in source.glob(game.name + "*.7z")]
    outputs = {}
    for src in sources:
        with tempfile.TemporaryDirectory() as temp:
            folder = src
            if src.is_file():
                folder = Path(temp)
                try:
                    subprocess.run(["tar", "-xf", str(src.resolve()), "-C", temp,
                                    "*.gsflib", "!playlist.m3u", "*.minigsf"], check=True)
                except (OSError, subprocess.CalledProcessError) as exc:
                    raise ValueError("Cannot unpack Final Fantasy GSF archive") from exc
            libs = list(folder.glob("*.gsflib"))
            if len(libs) != 1:
                raise ValueError("Expected one Final Fantasy library per GSF set")
            code, _ = library(libs[0])
            name = GAMES[code].name
            if name in outputs:
                raise ValueError("Duplicate Final Fantasy GSF set")
            tasks = tracks(libs[0])
            cover = (covers / (code + ".png")).read_bytes()
            if jobs == 1:
                outputs[name] = package(code, map(convert, tasks), cover, tag)
            else:
                with ProcessPoolExecutor(jobs) as pool:
                    outputs[name] = package(code, pool.map(convert, tasks), cover, tag)
    if not outputs:
        raise ValueError("Expected a supported Final Fantasy GSF set")
    return outputs
