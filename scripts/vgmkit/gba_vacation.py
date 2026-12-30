"""Log the AMVJ sequencer's two timer-driven voices and four Game Boy channels."""

import hashlib
import json
import math
import struct
import subprocess
import tempfile
import textwrap
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

from gba_mana import sample, seam
from gba_psg import GbaPsg
from gba_sappy import FPS, ROM, duration, read_gsf, ticks
from ymz280 import YmzWriter


SHA256 = "aa3a83d15d6e12d4633fedf92fa4c6b0b61e161bf2b998f17234724adf367ddb"
PLAYLIST_SHA = "d71e6113a95640bcb3a7913f13dd5482c8e9acee4a5cf51843279fe6ff79f725"
MUSIC = "Magical Vacation"
EFFECTS = MUSIC + " (Sound Effects)"
TRACKS = 0x02000EF0
VOICES = 0x0200119C
TIMERS = 0x04000100
# Two blank entries and three commands that only switch off tracks.
EMPTY = {0, 63, 76, 77, 255}


@lru_cache(maxsize=1)
def library(path):
    addr, rom, _ = read_gsf(path)
    if addr != ROM or hashlib.sha256(rom).hexdigest() != SHA256:
        raise ValueError("Unsupported Magical Vacation GSF library")
    return rom


def trace(rom, song, seconds):
    """Read PCM starts from Timer 0/1 and envelopes from the IRQ state."""
    from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM, UC_HOOK_CODE, UC_HOOK_MEM_WRITE
    from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0
    from unicorn.arm_const import UC_ARM_REG_R7, UC_ARM_REG_SP, UC_CPU_ARM_TI925T

    u = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    u.ctl_set_cpu_model(UC_CPU_ARM_TI925T)
    for addr, size in ((0x02000000, 0x40000), (0x03000000, 0x8000),
                       (0x04000000, 0x1000), (ROM, len(rom))):
        u.mem_map(addr, size)
    # The driver can issue a PSG rest on a Direct Sound track. Its
    # register lookup then lands on the pan masks after the table.
    for mask in (0x88442211, 0x77BBDDEE):
        u.mem_map(mask & ~4095, 4096)
    u.mem_write(ROM, rom)
    u.reg_write(UC_ARM_REG_SP, 0x03007F00)
    jumps = defaultdict(list)
    psg, pcm, starts = [], [], set()
    frame = 0

    def call(pc):
        u.reg_write(UC_ARM_REG_LR, 0x02010000)
        u.emu_start(pc, 0x02010000, count=20000)
        if u.reg_read(UC_ARM_REG_PC) != 0x02010000:
            raise ValueError(f"AMVJ song {song} stalled at frame {frame}")

    def store(cpu, access, addr, size, value, context):
        psg.append((frame, addr, size, value))

    def timer(cpu, access, addr, size, value, context):
        if addr & 2 and value & 0x80:
            starts.add((addr - TIMERS) // 4)

    def jump(cpu, addr, size, context):
        jumps[cpu.reg_read(UC_ARM_REG_R7)].append(frame)

    u.hook_add(UC_HOOK_MEM_WRITE, store, begin=0x04000060, end=0x0400009F)
    u.hook_add(UC_HOOK_MEM_WRITE, timer, begin=TIMERS, end=TIMERS + 7)
    u.hook_add(UC_HOOK_CODE, jump, begin=0x0805CB54, end=0x0805CB54)
    call(0x0805BF3C)
    u.reg_write(UC_ARM_REG_R0, song)
    call(0x0805BEAC)
    call(0x0805C2C8)
    previous = [None, None]
    stopped = False
    peak = 0
    for frame in range(round(seconds * FPS)):
        starts.clear()
        call(0x0805C2C8)
        state = u.mem_read(TRACKS, VOICES + 32 - TRACKS)
        timers = u.mem_read(TIMERS, 8)
        for ch in range(2):
            reload, control = struct.unpack_from("<HH", timers, ch * 4)
            if not control:
                if previous[ch] is not None:
                    pcm.append((frame, ch, 0, 0, 0, 0, 0, 0))
                    previous[ch] = None
                continue
            if control != 0x80:
                raise ValueError(f"Unsupported AMVJ timer configuration {control:#x}")
            cursor, end, loop, level = struct.unpack_from(
                "<IIII", state, VOICES - TRACKS + ch * 16)
            # Each trigger primes the FIFO with one word before writing
            # the cursor. The IRQ would consume it four bytes at a time.
            hz = 16_777_216 / (65536 - reload)
            current = cursor - 4, end, loop, hz, level, level
            if ch in starts or previous[ch] is None:
                pcm.append((frame, ch, *current))
            elif current != previous[ch]:
                pcm.append((frame, ch, -1, 0, 0, *current[3:]))
            previous[ch] = current
        peak = max(peak, sum(v is not None and v[-1] > 0 for v in previous))
        if not any(active & 1 for active in state[:12*56:56]):
            stopped = True
            break
    return dict(song=song, frames=frame+1, stopped=stopped, jumps=dict(jumps),
                pcm=pcm, psg=psg, peak=peak)


def lengths(data):
    if data["stopped"]:
        return None, ticks(data["frames"] + 3)
    song = data["song"]
    periods = []
    entry = 0
    for ch, jumps in data["jumps"].items():
        if len(jumps) < 2:
            raise ValueError(f"Need another loop of AMVJ {song} channel {ch}")
        period = jumps[1] - jumps[0]
        if period <= 0 or any(b - a != period for a, b in zip(jumps, jumps[1:])):
            raise ValueError(f"Irregular jumps on AMVJ {song} channel {ch}")
        entry = max(entry, jumps[0] - period)
        periods.append(period)
    if not periods:
        raise ValueError(f"AMVJ {song} has no end or loop")
    if song == 49:
        # The surf layers only align every 148,800 frames.
        return None, ticks(entry + 2 * max(periods))
    period = math.lcm(*periods)
    start = seam(data, entry, period)
    return ticks(start), ticks(start + period)


def clock_for(rates):
    """Fit the 9-bit YMZ280B pitch grid to the original timer rates."""
    if not rates:
        return 16_934_400
    rates = sorted(set(rates))
    low = max(6_300_000, math.ceil(max(rates) * 192))
    if low > 16_934_400:
        raise ValueError("AMVJ sample rate outside the YMZ280B range")

    def error(clock):
        step = clock / (384 * 256)
        return max(abs(round(hz / step) * step / hz - 1) for hz in rates)

    # Retain the original waveforms and loop points. A coarse search
    # followed by local refinement keeps the worst note below ten cents.
    best = min(range(low, 16_934_401, 4000), key=error)
    return min(range(max(low, best - 4000), min(best + 4000, 16_934_400) + 1, 40),
               key=error)


def encode(rom, data):
    song = data["song"]
    loop, end = lengths(data)
    if end > ticks(data["frames"] + 3):
        raise ValueError(f"Trace too short for AMVJ {song}")
    writer = YmzWriter(clock_for([e[5] for e in data["pcm"] if e[2] > 0]))
    psg = GbaPsg(writer)
    stores = iter(data["psg"])
    store = next(stores, None)
    samples = {}
    for frame, ch, start, stop, repeat, hz, left, right in data["pcm"]:
        t = ticks(frame)
        if t >= end:
            break
        while store and store[0] <= frame:
            psg.write(ticks(store[0]), *store[1:])
            store = next(stores, None)
        if not start:
            writer.note_off(t, ch)
            continue
        # The IRQ scales signed bytes by (level + 1) / 256 before the
        # Direct Sound output. Both buses are routed to both speakers.
        params = hz, (left + 1) / 256, (right + 1) / 256
        if start == -1:
            writer.update(t, ch, *params)
        else:
            if start not in samples:
                samples[start] = sample(rom, start, stop, repeat)
            writer.note_on(t, ch, *samples[start], *params)
    while store and ticks(store[0]) < end:
        psg.write(ticks(store[0]), *store[1:])
        store = next(stores, None)
    if not (samples or psg.triggers) or psg.warnings:
        raise ValueError(f"Bad AMVJ capture {song} {psg.warnings}")
    if writer.clipped_rates or writer.max_pitch_error_cents > 10:
        raise ValueError(f"AMVJ timer rates out of tune for {song}")
    mixed = bool(psg.triggers and samples)
    gain = 10.5 if mixed else (4.5 if psg.triggers else -1.5)
    raw = writer.finish(end, loop, gain_db=gain, dmg_volume=232 if mixed else None)
    chips = [name for name, used in (("YMZ280B", samples), ("Game Boy DMG", psg.triggers)) if used]
    return raw, dict(id=song, ticks=end, loop=loop, chips=chips, peak=data["peak"],
                     samples=len(samples), psg=psg.channel_triggers,
                     cents=writer.max_pitch_error_cents)


def tracks(folder):
    playlist = (folder / "!playlist.m3u").read_bytes()
    if hashlib.sha256(playlist).hexdigest() != PLAYLIST_SHA:
        raise ValueError("Expected the original AMVJ GSF playlist")
    lib = folder / "AGB-AMVJ-JPN.gsflib"
    library(lib)
    songs = {}
    for name in playlist.decode("ascii").splitlines():
        addr, patch, tags = read_gsf(folder / name)
        song = int.from_bytes(patch, "little")
        if (addr != 0x08000404 or len(patch) != 4 or tags["_lib"] != lib.name
                or name != f"AGB-AMVJ-JPN-{song:04}.minigsf"):
            raise ValueError(f"Unexpected AMVJ patch {name}")
        # The GSF timings for 35, 43 and 73 stop before some of the
        # longer simultaneous parts finish repeating.
        songs[song] = 205 if song in (35, 43, 73) else duration(tags) + 8
    titles = json.loads(Path(__file__).with_name("vacation_titles.json").read_text("utf8"))
    if len(songs) != len(titles) or set(songs) != {row[0] for row in titles}:
        raise ValueError("Incomplete AMVJ song list")
    for index, (song, en, ja) in enumerate(titles, 1):
        yield lib, song, songs[song], f"{index:02}", en, ja
    for song in sorted(set(range(278)) - EMPTY - songs.keys()):
        yield lib, song, 100 if song in (49, 50) else 18, f"{song:03}", "", ""


def effect_title(song, info):
    if song in (31, 49, 50, 64):
        return {
            31: ("Layered Samples", "重なるサンプル音"),
            49: ("Seashore", "波の音"),
            50: ("Pulse Loop", "パルスループ"),
            64: ("Long Sample", "ロングサンプル"),
        }[song]
    kinds = (("Pulse", "パルス"), ("Pulse 2", "パルス２"), ("Wave", "波形"), ("Noise", "ノイズ"))
    used = [k for k, count in zip(kinds, info["psg"]) if count]
    return " + ".join(k[0] for k in used), "＋".join(k[1] for k in used)


def convert(task):
    lib, song, seconds, number, en, ja = task
    rom = library(lib)
    raw, info = encode(rom, trace(rom, song, seconds))
    effect = not en
    if effect:
        en, ja = effect_title(song, info)
        en, ja = f"{en} (ID {song})", f"{ja}（ID {song}）"
    return number, en, ja, raw, info, effect


def notes(songs, effect):
    from package_txt import song_list

    lines = [
        "*" * 47,
        "* VGM " + ("sound effects package" if effect else "music package").ljust(40) + "*",
        "* http://vgmrips.net/                         *",
        "*" * 47,
        "Game name:           Magical Vacation",
        "System:              Nintendo Game Boy Advance",
        "Sound hardware:      YMZ280B, Game Boy DMG",
        "",
        "Sound:               Tsukasa Masuko",
        "Game developer:      Brownie Brown",
        "Game publisher:      Nintendo",
        "Game release date:   2001-12-07 (Japan)",
        "",
        "Package created by:  denjhang",
        "Package version:     1.00",
        "",
        "Sounds in driver ID order" if effect else "Music in estimated story order",
        *song_list(songs),
        "", "", "Notes:", "",
    ]
    paragraphs = [
        "The Japanese GSF set was ripped by loveemu. The original sequencer controls two "
        "sample voices and four Game Boy channels. YMZ280B plays the source instruments "
        "at rates derived from the two GBA timers. Each track uses a clock selected to "
        "reduce tuning error.",
    ]
    if effect:
        paragraphs += [
            "The sounds outside the playlist are named by sound source and driver ID. "
            "Two empty entries and three stop commands have been omitted.",
            "The independent loops of ID 49 take over 41 minutes to align. This excerpt "
            "includes two passes through the longer part.",
        ]
    else:
        paragraphs += [
            "The source playlist supplies IDs and durations only. The scene names and "
            "order are editorial estimates based on the FOREIGNSKY scene list, chapter "
            "timings and the driver loops. Several scenes share similar timings. The "
            "original sound ID is in each GD3 note.",
        ]
    for paragraph in paragraphs:
        lines.extend(textwrap.wrap(paragraph, width=47, break_on_hyphens=False))
        lines.append("")
    return "\r\n".join(lines).encode("ascii")


def package(results, cover, tag):
    files = {MUSIC: {}, EFFECTS: {}}
    songs = {MUSIC: [], EFFECTS: []}
    for number, en, ja, raw, info, effect in results:
        name = EFFECTS if effect else MUSIC
        desc = f"AMVJ ID {info['id']}. Brownie Brown driver on " + " + ".join(info["chips"]) + "."
        desc += " Editorial sound description." if effect else " Estimated scene title and order."
        if info["id"] == 49:
            desc += " Excerpt of two independent parts."
        fields = [en, ja, name, "マジカルバケーション" + ("（効果音）" if effect else ""),
                  "Nintendo Game Boy Advance", "ゲームボーイアドバンス",
                  "Tsukasa Masuko", "増子司",
                  "2001-12-07", "denjhang", desc]
        gd3 = 20 + struct.unpack_from("<I", raw, 20)[0]
        vgm = tag(raw[:gd3], fields)
        stem = number + " " + en
        files[name][stem + ".vgm"] = vgm
        songs[name].append((stem + ".vgz", vgm))
    for name, items in files.items():
        items[name + ".m3u"] = "".join(n + "\r\n" for n in items).encode("ascii")
        items[name + ".txt"] = notes(songs[name], name == EFFECTS)
        items[name + ".png"] = cover
    return files


def build(source, cover, tag, jobs):
    if not 1 <= jobs <= 32:
        raise ValueError("--jobs must be between 1 and 32")
    with tempfile.TemporaryDirectory() as tmp:
        folder = source
        if source.is_file():
            folder = Path(tmp)
            try:
                subprocess.run(["tar", "-xf", str(source.resolve()), "-C", tmp,
                                "AGB-AMVJ-JPN.gsflib", "!playlist.m3u", "*.minigsf"], check=True)
            except (OSError, subprocess.CalledProcessError) as exc:
                raise ValueError("Cannot unpack Magical Vacation. Supply an extracted folder.") from exc
        tasks = list(tracks(folder))
        if jobs == 1:
            return package(map(convert, tasks), cover, tag)
        with ProcessPoolExecutor(jobs) as pool:
            return package(pool.map(convert, tasks), cover, tag)
