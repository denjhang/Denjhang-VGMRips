"""Iridion II (AI2E). Use the original Shin'en GAX sequencer and instrument envelopes."""

import hashlib
import struct
import subprocess
import tempfile
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

from gba_sappy import ROM, FPS, duration, read_gsf, ticks, _word
from ymz280 import YmzWriter, stretch


MUSIC = "Iridion II"
EXTRA = "Iridion II (Title Variations)"
TITLE = 0x08141640
WORK = 0x02004000
LIB = "AGB-AI2E-USA.gsflib"
SHA = "147a521a58ff154e478443d18f6f151af4c734fd661523cf970f62008f88b48e"
SIGN = bytes(i ^ 128 for i in range(256))


@lru_cache(maxsize=1)
def library(lib):
    addr, rom, _ = read_gsf(lib)
    if addr != ROM or hashlib.sha256(rom).hexdigest() != SHA:
        raise ValueError("Expected Iridion II US GAX GSF")
    return rom


def trace(rom, song, seconds):
    """Record each GAX kernel call. Positions are signed 21.11 relative to sample end."""
    from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM, UC_HOOK_CODE, UC_HOOK_INTR
    from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,
                                   UC_ARM_REG_R4, UC_ARM_REG_R6, UC_ARM_REG_LR,
                                   UC_ARM_REG_SP, UC_ARM_REG_PC, UC_CPU_ARM_TI925T)

    u = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    u.ctl_set_cpu_model(UC_CPU_ARM_TI925T)
    for addr, size in ((0x02000000, 0x40000), (0x03000000, 0x8000),
                       (0x04000000, 4096), (ROM, len(rom))):
        u.mem_map(addr, size)
    u.mem_write(ROM, rom)
    u.reg_write(UC_ARM_REG_SP, 0x03007E00)

    def rd(addr, width=4):
        return int.from_bytes(u.mem_read(addr, width), "little")

    def wr(addr, value, width=4):
        u.mem_write(addr, value.to_bytes(width, "little"))

    def bios(cpu, number, user):
        call = rd(cpu.reg_read(UC_ARM_REG_PC) - 2, 1)
        a, b, c = (u.reg_read(k) for k in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2))
        if number == 2 and call in (11, 12):
            width = 4 if call == 12 or c & 0x4000000 else 2
            count = c & 0x1FFFFF
            block = (bytes(u.mem_read(a, width)) * count if c & 0x1000000
                     else bytes(u.mem_read(a, width * count)))
            u.mem_write(b, block)
        elif number == 2 and call in (6, 7):
            if call == 7:
                a, b = b, a
            u.reg_write(UC_ARM_REG_R0, a // b)
            u.reg_write(UC_ARM_REG_R1, a % b)
        else:
            raise ValueError(f"Unsupported GAX interrupt {call}")

    def run(addr, arg=0):
        u.reg_write(UC_ARM_REG_LR, 0x0203FF01)
        u.reg_write(UC_ARM_REG_R0, arg)
        u.emu_start(addr | 1, 0x0203FF00, count=400_000)
        if u.reg_read(UC_ARM_REG_PC) != 0x0203FF00:
            raise ValueError("GAX frame over budget")

    u.hook_add(UC_HOOK_INTR, bios)
    params = 0x03000980
    run(0x0801852C, params)
    wr(params + 0x30, song)
    wr(params + 0x2C, 0x08110B20)
    wr(params + 0x38, 0, 1)
    wr(params + 14, 2, 2)
    run(0x08018308, params)
    if rd(params + 4) >= 0x30000:
        raise ValueError("GAX work area too large")
    wr(params, WORK)
    wr(params + 0x12, 65535, 2)
    run(0x08018A0C, params)
    player = rd(WORK + 24)
    voices = rd(player + 32)
    channels = rd(song, 2)
    if channels > 20 or rd(player) != song:
        raise ValueError("GAX song did not initialize")
    regular, reverse = rd(WORK + 96), rd(WORK + 100)
    previous = [None] * channels
    events, pats = [], {}
    loop, end = None, round(seconds * FPS)
    block = rd(rd(WORK + 0x24) + 4, 2)

    def kernel(cpu, addr, size, user):
        # The renderer would mix unsigned PCM into a mono buffer. Preserve
        # individual voice data and advance its cursor without summing audio.
        args = cpu.reg_read(UC_ARM_REG_R0)
        ch = (cpu.reg_read(UC_ARM_REG_R4) - voices) // 72
        limit = cpu.reg_read(UC_ARM_REG_R6) >> 11
        stop, _, count, pos, span, gain, step = struct.unpack("<IIIiIIi", u.mem_read(args, 28))
        if count != block or not 0 <= ch < channels or not span:
            raise ValueError(f"Invalid GAX kernel {count} {block} {ch} {span}")
        base = stop - limit
        first = pos + (limit << 11)
        if addr == regular:
            new = pos + step * count
            if new >= 0:
                new = new % span - span
            wr(args + 12, new & 0xFFFFFFFF)
        if gain:
            mixed[ch] = (base, stop, first, span >> 11, gain, step, addr == reverse)

    # Keep the original bidirectional kernel to retain its exact turnarounds.
    u.mem_write(regular, bytes.fromhex("1eff2fe1"))
    for addr in (regular, reverse):
        u.hook_add(UC_HOOK_CODE, kernel, begin=addr, end=addr)
    for frame in range(end):
        mixed = {}
        run(0x08019430)
        run(0x08019550)
        info = u.mem_read(player, 28)
        order = struct.unpack_from("<H", info, 12)[0]
        if info[25]:
            if order in pats:
                loop, end = pats[order], frame
                break
        pats.setdefault(order, frame)
        for ch in range(channels):
            current = mixed.get(ch)
            prev = previous[ch]
            if current:
                base, stop, first, span, gain, step, rev = current
                if not (ROM <= base < stop <= ROM+len(rom) and first >= 0):
                    raise ValueError(f"Invalid sample in GAX song {song:x}, frame {frame}, ch {ch}: {current}")
                if not prev or prev[:4] != current[:4] or (step < 0) != (prev[5] < 0):
                    events.append((frame, ch, base, stop, first >> 11, span, gain, step, rev))
                elif prev[4:6] != current[4:6]:
                    events.append((frame, ch, -1, 0, 0, 0, gain, step, rev))
                advance = first + step * block
                limit = (stop - base) << 11
                if advance >= limit:
                    advance = limit - (span << 11) + (advance - limit) % (span << 11)
                previous[ch] = (base, stop, advance, span, gain, step, rev)
            elif prev:
                previous[ch] = None
                events.append((frame, ch, 0, 0, 0, 0, 0, 0, False))
    # These five cues end in a short idle pattern or restart.
    # Their GSF timings cover just one playthrough.
    if song in (0x08141B40, 0x08153C58, 0x08153DEC, 0x08143074, 0x08142D6C):
        loop = None
    u = None
    return dict(events=events, loop=loop, end=end, channels=channels, block=block, patterns=pats)


def title_channels(choice):
    """Apply the four faders of the title editor to the 20 source channels."""
    if len(choice) != 4 or any(not 0 <= i <= 3 for i in choice):
        raise ValueError("Expected four GAX title selectors in 0..3")
    lead, chords, bass, drums = choice
    return (lead, 4 + 2*chords, 5 + 2*chords, 12 + bass, 16 + drums)


@lru_cache(maxsize=128)
def resize(data, shift):
    # Keep the playback rate in the useful range of the YMZ's 9-bit FNUM.
    # Above it, use a short box filter before reducing the sample rate.
    if shift < 0:
        stride = 1 << -shift
        return bytes((sum(data[i:i+stride]) // len(data[i:i+stride])) ^ 128
                     for i in range(0, len(data), stride))
    pcm = data.translate(SIGN)
    if not shift:
        return pcm
    return stretch(pcm, None, 1 << shift)[0]


def encode(rom, d, choice=None, gain_db=0):
    voices = title_channels(choice) if choice is not None else range(d["channels"])
    mapping = {source: i for i, source in enumerate(voices)}
    events = [ev for ev in d["events"] if ev[1] in mapping]
    # Quantize once per attack, using its fastest bend to bound FNUM.
    maxima = {}
    previous = {}
    lengths = Counter()
    for j, (_, ch, base, stop, _, span, _, step, rev) in enumerate(events):
        if base > 0:
            previous[ch] = j
            lengths[base] = max(lengths[base], stop-base)
        if base:
            i = previous[ch]
            maxima[i] = max(maxima.get(i, 0), abs(step))
    writer = YmzWriter(12582912)
    hz = d["block"] * FPS / 2048
    active, banks = {}, {}
    for j, (frame, channel, base, stop, offset, span, volume, step, rev) in enumerate(events):
        t, ch = ticks(frame), mapping[channel]
        if not base:
            writer.note_off(t, ch)
            continue
        if base > 0:
            peak = maxima[j] * hz
            shift = 0
            while peak * 2.0**shift > 65536:
                shift -= 1
            while peak * 2.0**shift < 10500 and shift < 4:
                shift += 1
            active[ch] = shift
        shift = active[ch]
        speed = abs(step) * hz * 2.0**shift
        level = volume / 255
        if not base or not speed:
            raise ValueError("Missing GAX pitch")
        if base < 0:
            writer.update(t, ch, speed, level, level)
            continue
        n = stop - base
        limit = round(n * 2.0**shift)
        start = min(limit-1, round(offset * 2.0**shift))
        loop = max(0, min(limit-1, round((n-span) * 2.0**shift))) if span <= n else None
        key = base, shift, (limit, loop) if rev else None
        if key not in banks:
            data = rom[base-ROM:base-ROM+lengths[base]]
            bank = resize(data, shift)
            if rev and loop is not None:
                # The chip only supports forward loops. Append a reflected leg.
                bank = bank[:limit] + bank[loop:limit][::-1]
            banks[key] = bank
        bank = banks[key]
        if rev and loop is not None:
            if step < 0:
                start = min(len(bank)-1, 2*limit - start - 1)
            limit = len(bank)
        writer.note_on(t, ch, bank, loop, speed, level, level, offset=start, end=limit)
    if not writer.sample_count or writer.clipped_rates:
        raise ValueError(f"Invalid GAX capture, {writer.clipped_rates} rate errors")
    loop = ticks(d["loop"]) if d["loop"] is not None else None
    raw = writer.finish(ticks(d["end"]), loop, gain_db=gain_db)
    return raw, writer.max_pitch_error_cents


# Gains in the VGM header's 1/32-octave units, measured with libvgm.
GAIN = [11, 11, -34, 0, 20, -3, -32, 13, 1, 13, 4, 5, 6, 4, -6, 13, -26, 17, 2,
        -14, -13, 5, 32] + [-40] * 256 + [32, -13, 16]


def tracks(folder):
    playlist = (folder / "!playlist.m3u").read_bytes()
    if hashlib.sha256(playlist).hexdigest() != "69dfaa204363367dc62e388db5e16eae61b5f588fadff34065a15cdff99fc768":
        raise ValueError("Expected the tagged 282-entry AI2E playlist")
    lib = folder / LIB
    rom = library(lib)
    for index, name in enumerate(playlist.decode("ascii").splitlines(), 1):
        addr, patch, tags = read_gsf(folder / name)
        if addr != 0x08012494 or len(patch) != 8 or tags["_lib"] != LIB:
            raise ValueError(f"Invalid GAX miniGSF {name}")
        song = _word(patch, 0)
        choice = patch[4:] if song == TITLE else None
        if (not ROM <= song < ROM + len(rom) - 32 or
                (choice is not None) != (24 <= index <= 279) or
                choice is not None and any(x > 3 for x in choice)):
            raise ValueError(f"Unsupported GAX song or selector {name}")
        yield lib, index, song, duration(tags), choice, Path(name).stem


def capture(task):
    lib, index, song, seconds, choice, name = task
    return song, trace(library(lib), song, seconds)


def convert(tasks, jobs):
    # The title editor only mutes voices. Capture the 20 lanes together
    # once, then apply each miniGSF's fader settings independently.
    import math
    unique = {row[2]: row for row in tasks}
    if jobs == 1:
        traces = dict(map(capture, unique.values()))
    else:
        with ProcessPoolExecutor(jobs) as pool:
            traces = dict(pool.map(capture, unique.values()))
    for lib, index, song, _, choice, name in tasks:
        gain = GAIN[index-1] * 20 * math.log10(2) / 32
        raw, _ = encode(library(lib), traces[song], choice, gain)
        yield index, name, raw


def package(results, cover, tag):
    from package_txt import song_list

    output = {MUSIC: {}, EXTRA: {}}
    for index, stem, raw in results:
        group = EXTRA if 25 <= index <= 279 else MUSIC
        title = stem.split(" ", 1)[1]
        fields = [title, "", MUSIC, "", "Nintendo Game Boy Advance", "ゲームボーイアドバンス",
                  "Manfred Linzner", "", "2003-05-29", "denjhang",
                  f"AI2E GSF {index:03}. GAX instrument playback on YMZ280B."]
        output[group][stem + ".vgm"] = tag(raw[:20 + _word(raw, 20)], fields)
    for group, files in output.items():
        songs = [(n[:-4]+".vgz", b) for n, b in files.items()]
        files[group+".m3u"] = "".join(n+"\r\n" for n in files).encode("ascii")
        text = [
            "*" * 47, "* VGM music package                           *",
            "* http://vgmrips.net/                         *", "*" * 47,
            "Game name:           Iridion II",
            "System:              Nintendo Game Boy Advance",
            "Sound hardware:      YMZ280B" + (" (dual on selected tracks)" if group == MUSIC else ""),
            "Music author:        Manfred Linzner",
            "Sound driver:        GAX",
            "Game developer:      Shin'en Multimedia",
            "Game publisher:      Majesco",
            "Game release date:   2003-05-29",
            "", "Package created by:  denjhang", "Package version:     1.00",
            "", "Music in GSF playlist order", *song_list(songs), "", "Notes:", "",
            "US GSF set by loveemu, tagged by Anterag.",
            "Original GAX instruments and volume envelopes.",
            "The original GAX mix is mono. Sample loops",
            "that alternate direction use a reflected tail.",
            "", "Numbers follow the tagged GSF set.",
            "The main set includes title selection 024.",
            "The variations set contains selections 025",
            "through 279. Each uses five of the 20 lanes.",
        ]
        files[group+".txt"] = ("\r\n".join(text)+"\r\n").encode("ascii")
        files[group+".png"] = cover
    return output


def build(source, covers, tag, jobs):
    if not 1 <= jobs <= 32:
        raise ValueError("--jobs must be between 1 and 32")
    with tempfile.TemporaryDirectory() as tmp:
        if source.is_dir() and not (source / LIB).exists():
            hits = [p for p in source.glob("Iridion II*.7z") if "[tagged]" in p.name]
            if len(hits) != 1:
                raise ValueError("Expected one tagged AI2E GSF archive")
            source = hits[0]
        folder = source
        if source.is_file():
            folder = Path(tmp)
            subprocess.run(["tar", "-xf", str(source.resolve()), "-C", tmp,
                            LIB, "!playlist.m3u", "*.minigsf"], check=True)
        cover = (covers / "AI2E.png").read_bytes()
        tasks = list(tracks(folder))
        return package(convert(tasks, jobs), cover, tag)
