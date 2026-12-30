"""Shared loader and packager for the tagged Pokémon and Mother 1+2 sets."""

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
from gba_rescue import tune
from gba_sappy import Driver, ROM, duration, read_gsf, read_song
from gba_slides import interpolate


@dataclass(frozen=True)
class Bank:
    key: str
    driver: Driver
    filename: str
    rom_hash: str
    mini_hash: str


@dataclass(frozen=True)
class Album:
    code: str
    name: str
    japanese: str
    date: str
    developer: str
    authors: str
    playlist_hash: str
    banks: tuple[Bank, ...]
    titles: str
    credits: tuple[str, ...]

    @property
    def folder(self):
        return self.name.replace(": ", " - ")


@dataclass(frozen=True)
class Track:
    library: Path
    bank: Bank
    stem: str
    song: int
    tags: dict
    japanese: str


@lru_cache(maxsize=1)
def library(path, bank):
    address, rom, _ = read_gsf(path)
    if address != ROM or hashlib.sha256(rom).hexdigest() != bank.rom_hash:
        raise ValueError(f"Unexpected {bank.key} GSF library")
    return rom


def tracks(folder, game):
    """Bind both the playlist order and the miniGSF patches to their original banks."""
    raw = (folder / "!playlist.m3u").read_bytes()
    if hashlib.sha256(raw).hexdigest() != game.playlist_hash:
        raise ValueError(f"Expected the original {game.code} playlist")
    titles = json.loads(Path(__file__).with_name(game.titles).read_text("utf8"))
    names = iter(raw.decode("ascii").splitlines())
    tasks = []
    for bank in game.banks:
        lib = folder / bank.filename
        library(lib, bank)
        digest = hashlib.sha256()
        for expected, japanese in titles[bank.key]:
            name = next(names, None)
            if not name:
                raise ValueError(f"Too few entries in the {game.code} playlist")
            mini = folder / name
            song, tags = read_song(mini, bank.driver, lib.name)
            if song != expected or not tags.get("title") or not japanese or duration(tags) > 360:
                raise ValueError(f"Unexpected {game.code} miniGSF in {name}")
            digest.update(mini.read_bytes())
            tasks.append(Track(lib, bank, mini.stem, song, tags, japanese))
        if digest.hexdigest() != bank.mini_hash:
            raise ValueError(f"Expected the original {bank.key} miniGSFs")
    if next(names, None) is not None:
        raise ValueError(f"Too many entries in the {game.code} playlist")
    return tasks


def encode(task, data, limits):
    rom = library(task.library, task.bank)
    if data["pcm"] and not any(left or right for *_, left, right in data["pcm"]):
        raise ValueError(f"PCM envelopes did not advance in {task.stem}")
    bank, adjusted = tune(rom, data, limits[1])
    vgz, report = gba.encode(bank, adjusted, task.tags, bounds=limits)
    # Wide bends may just exceed the default limit on doubling a sample.
    # Try another rate ceiling, keeping whichever whole song tunes better.
    if report["max_pitch_error_cents"] > 14:
        alternate_bank, alternate = tune(rom, data, limits[1], max_rate=68_000)
        alt, check = gba.encode(alternate_bank, alternate, task.tags, bounds=limits)
        if (not check["clipped_rates"]
                and check["max_pitch_error_cents"] < report["max_pitch_error_cents"]):
            vgz, report = alt, check
            bank, adjusted = alternate_bank, alternate
        if report["max_pitch_error_cents"] > 14:
            clock = report["ymz_clock"]
            refined, error = interpolate(adjusted, limits[1], clock)
            vgz, report = gba.encode(bank, refined, task.tags, bounds=limits, clock=clock)
            report["max_pitch_error_cents"] = max(report["max_pitch_error_cents"], round(error, 2))
    if report["warnings"] or report["clipped_rates"] or report["ymz_chips"] > 1:
        raise ValueError(f"Unexpected chip configuration in {task.stem}")
    return task, gzip.decompress(vgz), report


def notes(game, songs, chips):
    lines = [
        "*" * 47,
        "* VGM music package                           *",
        "* http://vgmrips.net/                         *",
        "*" * 47,
    ]
    for label, value in (
            ("Game name", game.name),
            ("System", "Nintendo Game Boy Advance"),
            ("Sound hardware", chips),
            ("Music authors", game.authors),
            ("Game developer", game.developer),
            ("Game publisher", "Nintendo"),
            ("Game release date", game.date + " (Japan)"),
            ("Package created by", "denjhang"),
            ("Package version", "1.00")):
        if label in ("Music authors", "Package created by"):
            lines.append("")
        lines.extend(textwrap.wrap(value, width=47, initial_indent=(label + ":").ljust(21),
                                   subsequent_indent=" " * 21, break_on_hyphens=False))
    lines.extend(["", "Music in GSF playlist order", *package_txt.song_list(songs),
                  "", "", "Notes:", ""])
    for paragraph in (*game.credits,
            "Track numbers and English filenames follow the supplied playlist. "
            "The Japanese track titles are editorial translations.",
            "The original MP2K sequencer drives individual sample voices. YMZ280B plays "
            "the instruments with their envelopes, pitch bends and loop points. "
            "Some instruments use alternate sample rates to improve pitch accuracy. "
            "The GBA output mixer and its reverb are omitted."):
        lines.extend(textwrap.wrap(paragraph, width=47, break_on_hyphens=False))
        lines.append("")
    return "\r\n".join(lines).encode("ascii")


def package(game, results, cover, tag, credits):
    files, songs = {}, []
    pcm = psg = False
    for task, raw, report in results:
        pcm |= bool(report["pcm_key_ons"])
        psg |= any(report["psg_triggers"])
        artist, artist_ja, note = credits(task)
        fields = [task.tags["title"], task.japanese, game.name, game.japanese,
                  "Nintendo Game Boy Advance", "ゲームボーイアドバンス", artist, artist_ja,
                  game.date, "denjhang", note]
        gd3 = 20 + struct.unpack_from("<I", raw, 20)[0]
        vgm = tag(raw[:gd3], fields)
        files[task.stem + ".vgm"] = vgm
        songs.append((task.stem + ".vgz", vgm))
    if len(files) != len(songs) or not (pcm or psg):
        raise ValueError(f"Invalid {game.code} track list")
    chips = ", ".join(name for present, name in ((pcm, "YMZ280B"), (psg, "Game Boy DMG"))
                      if present)
    files[game.folder + ".m3u"] = "".join(n + "\r\n" for n in files).encode("ascii")
    files[game.folder + ".txt"] = notes(game, songs, chips)
    files[game.folder + ".png"] = cover
    return {game.folder: files}


def build_set(source, covers, tag, jobs, games, convert, credits):
    if not 1 <= jobs <= 32:
        raise ValueError("--jobs must be between 1 and 32")
    with tempfile.TemporaryDirectory() as tmp:
        folder = source
        if source.is_file():
            folder = Path(tmp)
            try:
                subprocess.run(["tar", "-xf", str(source.resolve()), "-C", tmp,
                                "*.gsflib", "!playlist.m3u", "*.minigsf"], check=True)
            except (OSError, subprocess.CalledProcessError) as exc:
                raise ValueError(f"Cannot unpack {source.name} with tar") from exc
        found = [game for game in games if all((folder / b.filename).is_file()
                                               for b in game.banks)]
        if len(found) != 1:
            raise ValueError(f"Expected one supported GSF set in {source}")
        game = found[0]
        cover = (covers / (game.code + ".png")).read_bytes()
        tasks = tracks(folder, game)
        if jobs == 1:
            return package(game, map(convert, tasks), cover, tag, credits)
        with ProcessPoolExecutor(jobs) as pool:
            return package(game, pool.map(convert, tasks), cover, tag, credits)
