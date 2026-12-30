"""Iridion 3D. Capture the early GAX voice kernels before signed PCM summation."""

import hashlib
import struct
import subprocess
import tempfile
import textwrap
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

from gba_sappy import ROM, FPS, _word, duration, read_gsf, ticks
from package_txt import song_list
from ymz280 import YmzWriter, stretch


GAME = "Iridion 3D"
LIB = "AGB-AI3E-USA.gsflib"
LIB_SHA = "015cebe288a56ac42a7082d6e5bfa731760433f48cc8038385eb78b86990d22a"
PLAYLIST_SHA = "334148b145aff04dee39d8c0c5f3c062ad7e6aca7ea6f778621f0daad0cc6bff"
SELECTORS_SHA = "762067d637e7746a087cbf23d547b6b4e5dcc24dc75f525caf492e1fd15dc4fa"
SINGLE = {1, 6, 21, 22}


@lru_cache(maxsize=1)
def library(lib):
    addr, data, _ = read_gsf(lib)
    if addr != ROM or hashlib.sha256(data).hexdigest() != LIB_SHA:
        raise ValueError("Expected Iridion 3D GSF library")
    return data


def tracks(folder):
    lib = folder / LIB
    library(lib)
    playlist = (folder / "!playlist.m3u").read_bytes()
    if hashlib.sha256(playlist).hexdigest() != PLAYLIST_SHA:
        raise ValueError("Unexpected AI3E playlist")
    names = playlist.decode("ascii").splitlines()
    digest = hashlib.sha256()
    for name in names:
        digest.update((folder / name).read_bytes())
    if digest.hexdigest() != SELECTORS_SHA:
        raise ValueError("Unexpected AI3E song selectors or tags")
    for i, name in enumerate(names, 1):
        addr, patch, tags = read_gsf(folder / name)
        if addr != 0x08004190 or len(patch) != 4 or tags["_lib"] != LIB:
            raise ValueError(f"Unexpected AI3E selector in {name}")
        song = _word(patch, 0)
        if not 0x08199A18 <= song <= 0x081A4F40:
            raise ValueError("Invalid GAX song pointer")
        yield lib, i, song, duration(tags), Path(name).stem


def trace(rom, song, seconds):
    from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM, UC_HOOK_CODE, UC_HOOK_INTR
    from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R6, UC_ARM_REG_R9, UC_ARM_REG_R10,
                                   UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_SP, UC_CPU_ARM_TI925T)
    u = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    u.ctl_set_cpu_model(UC_CPU_ARM_TI925T)
    for addr, size in ((0x02000000, 0x40000), (0x03000000, 0x8000),
                       (0x04000000, 4096), (ROM, len(rom))):
        u.mem_map(addr, size)
    u.mem_write(ROM, rom)
    u.reg_write(UC_ARM_REG_SP, 0x03007E00)

    def rd(addr, width=4):
        return int.from_bytes(u.mem_read(addr, width), "little")

    def bios(cpu, number, user):
        call = rd(cpu.reg_read(UC_ARM_REG_PC) - 2, 1)
        if number != 2 or call not in (11, 12):
            raise ValueError(f"Unknown BIOS call {call}")
        src, dst, control = (cpu.reg_read(UC_ARM_REG_R0 + i) for i in range(3))
        width = 4 if call == 12 or control & 0x4000000 else 2
        count = control & 0x1FFFFF
        block = (bytes(cpu.mem_read(src, width)) * count if control & 0x1000000
                 else bytes(cpu.mem_read(src, width * count)))
        cpu.mem_write(dst, block)

    def run(addr, *args):
        u.reg_write(UC_ARM_REG_LR, 0x0203FF01)
        for i, value in enumerate(args):
            u.reg_write(UC_ARM_REG_R0 + i, value)
        u.emu_start(addr | 1, 0x0203FF00)
        if u.reg_read(UC_ARM_REG_PC) != 0x0203FF00:
            raise ValueError("Unexpected GAX stop")

    u.hook_add(UC_HOOK_INTR, bios)
    run(0x08020284, 0x02004000, 65535, song, 0x55F0)
    run(0x080209F0, 0xFFFFFFFF, 255)
    work = rd(0x03001684)
    links = rd(work)
    tracker = rd(links + 4)
    count = rd(song) - 2
    voices = rd(links + 8)
    block = rd(rd(work + 4) + 4, 2)
    if (not 1 <= count <= 9 or block != 448 or voices != tracker + 0x20C
            or any(rd(links + 8 + 4*i) != voices + 88*i for i in range(count))):
        raise ValueError("Unsupported GAX voice table")

    def voice(cpu, addr, size, user):
        # At this instruction the driver has built the eight ARM kernel
        # arguments, but has not yet rendered even the first sample.
        v = cpu.reg_read(UC_ARM_REG_R6)
        ch = (v - voices) // 88
        sp = cpu.reg_read(UC_ARM_REG_SP)
        base, _, pos, limit, n, offset, gain, step, _, _, mode = struct.unpack(
            "<IIi8I", cpu.mem_read(sp, 44))
        inst = cpu.reg_read(UC_ARM_REG_R9) + 28 * cpu.reg_read(UC_ARM_REG_R10)
        flags = rd(inst + 12, 2)
        start, end, span = struct.unpack("<III", cpu.mem_read(inst + 20, 12))
        direction, banked = struct.unpack("<bB", cpu.mem_read(v + 17, 2))
        if n != block or offset or not 0 <= ch < count or ch in mix:
            raise ValueError("Unexpected GAX segment")
        mix[ch] = (base, pos, limit, gain, step, flags, start, end, span, rd(v + 72),
                   mode, direction, banked)

    u.hook_add(UC_HOOK_CODE, voice, begin=0x08021524, end=0x08021524)
    rows, seen = [], {}
    previous = loop = None
    for frame in range(round((seconds * 1.14 + 3) * FPS)):
        mix = {}
        run(0x080206F4)
        order, row = struct.unpack("<HH", u.mem_read(tracker + 0x1FC, 4))
        if previous != (order, row):
            if (order, row) in seen:
                loop = seen[order, row]
                break
            seen[order, row] = frame
            previous = order, row
        # Preserve the cursor after all turns and wraps. A change before the
        # next call identifies retriggers and moving wavetable windows.
        memory = u.mem_read(voices, count * 88)
        after = [struct.unpack_from("<i", memory, k*88 + 68)[0] for k in range(count)]
        rows.append((order, row, mix, after))
    u = None
    return count, block, loop, rows


def attacks(rows, block):
    live, events = {}, []
    for frame, (_, _, mix, after) in enumerate(rows):
        for ch in sorted(live.keys() | mix.keys()):
            if ch not in mix or not mix[ch][3]:
                if live.pop(ch, None) is not None:
                    events.append((frame, ch, None, 0, 0))
                continue
            base, pos, size, gain, step, flags, lo, hi, span, offset, mode, direction, banked = mix[ch]
            if mode:
                loop, end, reverse = lo, hi, bool(flags & 256)
            elif banked:
                loop, end, reverse = offset, offset + span, False
            else:
                loop, end, reverse = None, size, False
            if not (0 < end <= size and (loop is None or 0 <= loop < end) and 0 < gain <= 256 and step):
                raise ValueError("Invalid AI3E sample")
            key = base, end, loop, reverse
            hz = step * block * FPS / 2048
            prev = live.get(ch)
            # A single nine-bit pitch scale cannot follow the widest slides.
            # When necessary switch to an equivalent wave at the live cursor.
            if not prev or prev[:2] != (key, pos) or not 12500 <= hz * prev[2][2] <= 65536:
                # A reflected loop traverses its second half in reverse.
                start = max(0, min(end - 1, pos >> 11))
                if reverse and direction < 0:
                    start = 2 * end - 1 - max(loop, start)
                shift = 0
                while hz * 2.0**shift > 58000:
                    shift -= 1
                while hz * 2.0**shift < 26000 and shift < 5:
                    shift += 1
                patch = (key, start, 2.0**shift, shift)
                events.append((frame, ch, patch, hz, gain))
            else:
                patch = prev[2]
                if (hz, gain) != prev[3:]:
                    events.append((frame, ch, None, hz, gain))
            live[ch] = (key, after[ch], patch, hz, gain)
    return events


def instrument(rom, key, shift):
    base, end, loop, reverse = key
    begin = base - ROM
    if not 0 <= begin < begin + end <= len(rom):
        raise ValueError("Unexpected AI3E instrument address")
    pcm = rom[begin:begin+end]
    if reverse:
        pcm += pcm[loop:][::-1]
    if shift >= 0:
        return stretch(pcm, loop, 1 << shift)
    stride = 1 << -shift
    samples = memoryview(pcm).cast("b")
    filtered = bytearray()
    for i in range(0, len(samples), stride):
        part = samples[i:i+stride]
        filtered.append(round(sum(part) / len(part)) & 255)
    return bytes(filtered), None if loop is None else min(len(filtered)-1, round(loop / stride))


def encode(rom, data, index, gain_db=-6):
    _, block, song_loop, rows = data
    if index in SINGLE:
        song_loop = None
        last = max(i for i, (_, _, mix, _) in enumerate(rows) if any(v[3] for v in mix.values()))
        rows = rows[:last+9]
    elif song_loop is None:
        raise ValueError(f"AI3E loop missing for {index}")
    events = attacks(rows, block)
    writer = YmzWriter(12_582_912)
    # A sweep can address hundreds of partly overlapping windows in one
    # wavetable. Store the source only once per pitch scale. Reverse loops
    # need a separate reflected tail for each turnaround.
    bank, factors, lengths = {}, {}, {}
    for _, _, patch, _, _ in events:
        if patch:
            (base, end, _, reverse), _, _, shift = patch
            if not reverse:
                lengths[base, shift] = max(lengths.get((base, shift), 0), end)
    for frame, ch, patch, hz, gain in events:
        t = ticks(frame)
        if not hz:
            writer.note_off(t, ch)
            continue
        level = gain / 1024
        if patch is not None:
            key, offset, factors[ch], shift = patch
            base, end, loop, reverse = key
            shared = key if reverse else (base, lengths[base, shift], None, False)
            if (shared, shift) not in bank:
                bank[shared, shift] = instrument(rom, shared, shift)[0]
            sample = bank[shared, shift]
            stop = len(sample) if reverse else max(1, round(end * factors[ch]))
            repeat = None if loop is None else min(stop-1, round(loop * factors[ch]))
            start = min(stop-1, round(offset * factors[ch]))
            writer.note_on(t, ch, sample, repeat, hz * factors[ch], level, level, offset=start, end=stop)
        else:
            writer.update(t, ch, hz * factors[ch], level, level)
    if writer.clipped_rates or not writer.sample_count:
        raise ValueError(f"Invalid AI3E sample rate in track {index}")
    loop_tick = None if song_loop is None else ticks(song_loop)
    vgm = writer.finish(ticks(len(rows)), loop_tick, gain_db=gain_db)
    return vgm, writer.max_pitch_error_cents


def convert(task):
    lib, index, song, seconds, stem = task
    rom = library(lib)
    raw, _ = encode(rom, trace(rom, song, seconds), index)
    return index, stem, raw


def package(results, cover, tag):
    files, songs = {}, []
    for index, stem, raw in results:
        fields = [stem.split(" ", 1)[1], "", GAME, "", "Nintendo Game Boy Advance",
                  "ゲームボーイアドバンス", "Manfred Linzner", "", "2001-05-29", "denjhang",
                  f"AI3E GSF {index:02}. Early GAX driver. YMZ280B instrument playback."]
        vgm = tag(raw[:20 + _word(raw, 20)], fields)
        files[stem + ".vgm"] = vgm
        songs.append((stem + ".vgz", vgm))
    lines = [
        "*" * 47, "* VGM music package                           *",
        "* http://vgmrips.net/                         *", "*" * 47,
        "Game name:           Iridion 3D", "System:              Nintendo Game Boy Advance",
        "Sound hardware:      YMZ280B (dual on selected tracks)",
        "Music author:        Manfred Linzner", "Sound driver:        GAX",
        "Game developer:      Shin'en Multimedia", "Game publisher:      Majesco",
        "Game release date:   2001-05-29", "", "Package created by:  denjhang",
        "Package version:     1.00", "", "Music in GSF playlist order",
        *song_list(songs), "", "", "Notes:", "",
    ]
    for paragraph in (
        "AI3E GSF by unknownfile, tagged by ahrbahr and Knurek. "
        "The playlist follows the supplied archive.",
        "The early GAX driver uses signed instrument samples, bidirectional loops "
        "and moving wavetable windows. The YMZ280B reads the same window data "
        "from shared sample banks. Reflected tails reproduce reverse loops.",
        "Wide pitch slides can switch sample rates at the current source position. "
        "Pitch resolution and key-on timing differ slightly from the original. "
        "The final GBA mixer and output quantization are omitted.",
    ):
        lines.extend(textwrap.wrap(paragraph, 47) + [""])
    files[GAME + ".m3u"] = "".join(name + "\r\n" for name in files).encode("ascii")
    files[GAME + ".txt"] = "\r\n".join(lines).encode("ascii")
    files[GAME + ".png"] = cover
    return {GAME: files}


def build(source, covers, tag, jobs):
    if not 1 <= jobs <= 32:
        raise ValueError("--jobs must be between 1 and 32")
    if source.is_dir() and not (source / LIB).exists():
        matches = list(source.glob("Iridion 3D*.7z"))
        if len(matches) != 1:
            raise ValueError("Expected one Iridion 3D GSF archive")
        source = matches[0]
    cover = (covers / "AI3E.png").read_bytes()
    with tempfile.TemporaryDirectory() as tmp:
        folder = source
        if source.is_file():
            folder = Path(tmp)
            subprocess.run(["tar", "-xf", str(source.resolve()), "-C", tmp,
                            LIB, "!playlist.m3u", "*.minigsf"], check=True)
        tasks = list(tracks(folder))
        if jobs == 1:
            return package(map(convert, tasks), cover, tag)
        with ProcessPoolExecutor(jobs) as pool:
            return package(pool.map(convert, tasks), cover, tag)
