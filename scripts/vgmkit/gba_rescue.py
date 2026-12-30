"""Build Pokémon Mystery Dungeon: Red Rescue Team from the local B24J GSF."""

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
from functools import lru_cache
from pathlib import Path

import gba
import package_txt
from gba_sappy import Driver, FPS, ROM, Player, duration, read_gsf, read_song, trace
from gba_sting import bounds


MUSIC = "Pokemon Mystery Dungeon - Red Rescue Team"
GAME = "Pokemon Mystery Dungeon: Red Rescue Team"
GAME_JA = "ポケモン不思議のダンジョン 赤の救助隊"
DRIVER = Driver("B24J", 0x08275388, 2, False)
SHA256 = "71c48b2dbaf1828381af84e9f5a3d3b9a045501b33b6c0a2f99cb206136f9473"
PLAYLIST_SHA = "0a5fbffce52f3a86e4fd9853d7af7e979f6d2cd5767dfbac2696277c493de9fe"


@lru_cache(maxsize=1)
def library(path):
    base, rom, _ = read_gsf(path)
    if base != ROM or hashlib.sha256(rom).hexdigest() != SHA256:
        raise ValueError("Unsupported B24J library")
    return rom


class RescuePlayer(Player):
    """Run B24J envelopes without calculating an unused reverb buffer."""

    def __init__(self, driver, rom, song):
        super().__init__(driver, rom, song)
        # These are Thumb offsets in the RAM copy of SoundMain for this
        # particular GSF. Skip the stereo buffer fill, then, only for
        # looping waves, the interpolation loop after the level stores.
        # One-shots must advance the native cursor to release their slot.
        # The driver does not consult the cursor of a looping wave for
        # voice allocation. YMZ280B handles that cursor independently.
        if self.mixer != 0x03000000 or self.channels != 5:
            raise ValueError("Unexpected B24J mixer")
        for addr, dest in ((0, 0x8E), (0x17C, 0x380)):
            opcode = 0xE000 + (dest - addr - 4) // 2
            self.cpu.mem_write(self.mixer + addr, struct.pack("<H", opcode))


def tracks(folder):
    playlist = (folder / "!playlist.m3u").read_bytes()
    if hashlib.sha256(playlist).hexdigest() != PLAYLIST_SHA:
        raise ValueError("Expected the complete B24J playlist")
    lib = folder / "AGB-B24J-JPN.gsflib"
    library(lib)
    titles = json.loads(Path(__file__).with_name("rescue_titles.json").read_text("utf8"))
    for number, (name, (expected, ja)) in enumerate(
            zip(playlist.decode("ascii").splitlines(), titles, strict=True), 1):
        mini = folder / name
        song, tags = read_song(mini, DRIVER, lib.name)
        stem, symbol = mini.stem[:-1].split(" [")
        en = tags["title"]
        if (song != expected or tags["game"] != GAME or duration(tags) > 750
                or (en != symbol and en.replace(": ", " - ") != stem[3:])):
            raise ValueError(f"Invalid B24J song or title in {name}")
        yield lib, number, song, tags, stem, symbol, ja


def loop_bounds(data, number, tags):
    """Check all active track positions, including waits and pattern call stacks."""
    states = data["positions"]
    if not states[-1]:
        return None, len(states)
    if number < 77 or number == 86:
        try:
            return bounds(data, False)
        except ValueError:
            # Journey of Fugitives has slightly less than two passes
            # in its timing tag. Still require the shared position test.
            start, end = gba.loop_frames(data, length_tolerance=1200)
            if start is None:
                raise
            return start, end
    # Long environment tags cover one pass. Compare the overlap after
    # the jump with the opening, allowing one or two frames of jitter.
    expected = round(FPS * duration(tags))
    past, periods = {}, Counter()
    for frame, state in enumerate(states):
        if state in past:
            distance = frame - past[state]
            if state and abs(distance - expected) < 15 * FPS:
                periods[distance] += 1
        past[state] = frame
    if periods:
        period = periods.most_common(1)[0][0]
        first = next(t for t, value in enumerate(states[:-period])
                     if value and value == states[t+period])
        overlap = len(states) - period - first
        same = sum(states[t] in states[t+period-2:t+period+3]
                   for t in range(first, len(states) - period))
        if overlap >= 5 * FPS and same >= 0.95 * overlap:
            return first + 1, first + 1 + period
    # Keep the whole GSF span for independently repeating ambience.
    # Do not force a VGM jump through unrelated phases.
    return None, expected


def octave_sample(pcm, loop, octave):
    """Return a wave and the exact ratio of new and old loop lengths."""
    if octave == 0:
        return pcm, loop, 1, 1
    src = memoryview(pcm).cast("b")
    if octave > 0:
        # Linear interpolation retains every original sample and keeps
        # the same straight segments as the chip's own interpolator.
        scale = 1 << octave
        out = bytearray(len(pcm) * scale)
        for i, a in enumerate(src):
            b = src[i+1] if i+1 < len(src) else src[loop] if loop is not None else 0
            for j in range(scale):
                out[i*scale+j] = (a + ((b-a)*j + scale//2)//scale) & 255
        return bytes(out), None if loop is None else loop * scale, scale, 1
    # A very fast instrument can consume 345,478 samples/s. Average
    # short groups separately for the attack and the loop. Compensate
    # using the measured loop ratio, including any partial last group.
    scale = 1 << -octave
    split = loop or 0
    out = bytearray()
    for begin, end in ((0, split), (split, len(src))):
        for i in range(begin, end, scale):
            group = src[i:min(end, i+scale)]
            out.append(round(sum(group) / len(group)) & 255)
    offset = (split + scale - 1) // scale
    return bytes(out), offset if loop is not None else None, len(out) - offset, len(src) - split


def tune(rom, data, end, *, max_rate=65_536):
    """Keep each note, including pitch bends, on one YMZ280B wave."""
    if not 0 < max_rate <= 88_200:
        raise ValueError("Invalid YMZ280B sample rate ceiling")
    events = data["pcm"]
    rate = data["rate"] / (1 << 23)
    spans = {}
    active = {}
    for i, (t, ch, addr, step, left, right) in enumerate(events):
        if t >= end:
            break
        if addr > 0:
            active[ch] = i
            spans[i] = [step, step]
        elif addr < 0:
            span = spans[active[ch]]
            span[0] = min(span[0], step)
            span[1] = max(span[1], step)

    bank, slots, adjusted = bytearray(), {}, []
    ratios = {}
    for i, (t, ch, addr, step, left, right) in enumerate(events):
        if t >= end:
            break
        if addr > 0:
            lo, hi = spans[i]
            if lo <= 0:
                raise ValueError("Invalid B24J playback rate")
            octave = 0
            while hi * rate * (2 ** octave) > max_rate:
                octave -= 1
            while lo * rate * (2 ** octave) < 9_000 and hi * rate * (2 ** octave) <= max_rate / 2:
                octave += 1
            key = addr, octave
            if key not in slots:
                pcm, loop, _ = gba.wave(rom, addr)
                wave, offset, mul, div = octave_sample(pcm, loop, octave)
                slots[key] = ROM + len(bank), mul, div
                bank.extend(rom[addr-ROM:addr-ROM+8])
                bank.extend(struct.pack("<II", offset or 0, len(wave)))
                bank.extend(wave)
            addr, mul, div = slots[key]
            ratios[ch] = mul, div
        if addr:
            mul, div = ratios[ch]
            step = round(step * mul / div)
        adjusted.append((t, ch, addr, step, left, right))
    return bytes(bank), dict(data, pcm=adjusted)


def capture(rom, number, song, tags):
    # Drop Unicorn's callback closures between songs in large builds.
    gc.collect()
    # The unused comedy cue ends about five seconds past its tag.
    seconds = duration(tags) + (12 if number == 59 or number >= 77 else 5)
    return trace(DRIVER, rom, song, seconds, stop_on_idle=True, player_type=RescuePlayer)


def encode(rom, task, data):
    lib, number, song, tags, stem, symbol, ja = task
    limits = loop_bounds(data, number, tags)
    bank, adjusted = tune(rom, data, limits[1])
    vgz, report = gba.encode(bank, adjusted, tags, bounds=limits)
    if report["warnings"] or report["clipped_rates"] or report["ymz_chips"] > 1:
        raise ValueError(f"Unexpected conversion result for {stem}")
    en = stem[3:] if number >= 77 else tags["title"]
    return stem, song, en, ja, symbol, gzip.decompress(vgz), report


def convert(task):
    lib, number, song, tags, *_ = task
    rom = library(lib)
    return encode(rom, task, capture(rom, number, song, tags))


def notes(songs):
    lines = [
        "*" * 47,
        "* VGM music package                           *",
        "* http://vgmrips.net/                         *",
        "*" * 47,
        "Game name:           Pokemon Mystery Dungeon:",
        "                     Red Rescue Team",
        "System:              Nintendo Game Boy Advance",
        "Sound hardware:      YMZ280B, Game Boy DMG",
        "",
        "Music authors:       Arata Iiyoshi,",
        "                     Atsuhiro Ishizuna",
        "Game developer:      Chunsoft",
        "Game publisher:      Nintendo",
        "Game release date:   2005-11-17 (Japan)",
        "",
        "Package created by:  denjhang",
        "Package version:     1.00",
        "",
        "Music in GSF playlist order",
        *package_txt.song_list(songs),
        "", "", "Notes:", "",
    ]
    for paragraph in (
        "Japanese GSF set ripped by CaitSith2 and tagged by banshiryuu and Knurek. "
        "The numbers and English titles follow the supplied set. The original internal "
        "names are in the GD3 notes. The final fifteen tracks are ambient sounds.",
        "The original MP2K sequence drives up to five sample voices and four Game Boy "
        "channels. YMZ280B plays the original samples with per-note pitch, envelope and "
        "stereo placement. The final GBA mixer and its reverb are omitted.",
        "Selected instruments use resampled versions for low and high notes. Their "
        "playback rates are adjusted by the same ratio to preserve pitch and loop length.",
    ):
        lines.extend(textwrap.wrap(paragraph, width=47, break_on_hyphens=False))
        lines.append("")
    return "\r\n".join(lines).encode("ascii")


def package(results, cover, tag):
    files, songs = {}, []
    for stem, song, en, ja, symbol, raw, report in results:
        desc = f"B24J ID {song}. {symbol}. MP2K instrument conversion."
        if report["reverb"]:
            desc += " GBA mixer reverb omitted."
        fields = [en, ja, GAME, GAME_JA, "Nintendo Game Boy Advance", "ゲームボーイアドバンス",
                  "Arata Iiyoshi, Atsuhiro Ishizuna", "飯吉新、石綱淳泰", "2005-11-17",
                  "denjhang", desc]
        gd3 = 20 + struct.unpack_from("<I", raw, 20)[0]
        vgm = tag(raw[:gd3], fields)
        files[stem + ".vgm"] = vgm
        songs.append((stem + ".vgz", vgm))
    files[MUSIC + ".m3u"] = "".join(n + "\r\n" for n in files).encode("ascii")
    files[MUSIC + ".txt"] = notes(songs)
    files[MUSIC + ".png"] = cover
    return {MUSIC: files}


def build(source, cover, tag, jobs):
    if not 1 <= jobs <= 32:
        raise ValueError("--jobs must be between 1 and 32")
    with tempfile.TemporaryDirectory() as tmp:
        folder = source
        if source.is_file():
            folder = Path(tmp)
            try:
                subprocess.run(["tar", "-xf", str(source.resolve()), "-C", tmp,
                                "AGB-B24J-JPN.gsflib", "!playlist.m3u", "*.minigsf"], check=True)
            except (OSError, subprocess.CalledProcessError) as exc:
                raise ValueError("Cannot unpack Red Rescue Team. Supply an extracted folder.") from exc
        tasks = list(tracks(folder))
        if jobs == 1:
            return package(map(convert, tasks), cover, tag)
        with ProcessPoolExecutor(jobs) as pool:
            return package(pool.map(convert, tasks), cover, tag)
