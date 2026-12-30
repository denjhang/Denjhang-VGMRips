"""Log the supplied Golden Sun GSF sets at the Camelot voice boundary."""

import hashlib
import json
import struct
import subprocess
import tempfile
import zlib
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

from gba import loop_frames
from gba_psg import GbaPsg
from gba_sappy import Driver, Player, ROM, FPS, _word, duration, read_gsf, read_song, ticks, wave
from c352 import C352Writer

DRIVERS = {
    "7309330fc50a6513facfcfe8704a1bec9460aea0942e3b8e3d3f41da837d62bd":
        Driver("AGSE", 0x0808A8F0, 2, False, (0x080F9009, 0x080F9011, 0x080006FD, 0x080F9019)),
    "9e863ab5c0fcbedeeaacc6b57ccd01b444333bb6292dae343504a81b8d0cf6e5":
        Driver("AGFE", 0x08013238, 2, False, (0x081C0009, 0x081C0011, 0x08000631, 0x080005E9)),
}
ONE = 1 << 23


@lru_cache(maxsize=1)
def library(path):
    addr, rom, _ = read_gsf(path)
    driver = DRIVERS.get(hashlib.sha256(rom).hexdigest())
    if addr != ROM or not driver:
        raise ValueError(f"Unsupported Golden Sun GSF library {path}")
    return driver, rom


class Camelot(Player):
    def __init__(self, driver, rom, song):
        self.sequel = driver.code == "AGFE"
        self.rom = rom
        self.boundary = 0x080006A0 if self.sequel else 0x08000758
        super().__init__(driver, rom, song)
        self.block = round(self.rate / FPS)

    def _run(self, addr, arg=0):
        # Perform the game's boot-time DMA of the resident IWRAM routines.
        if addr == 0x080F9009:
            self.cpu.mem_write(0x03000000, self.rom[0x770:0x1B70])
        elif addr == 0x081C0009:
            self.cpu.mem_write(0x03000100, self.rom[0x6B8:0x16B8])
            # ARM7TDMI's split Thumb BL (mov lr,r3 + lone second half)
            # misdecodes in Unicorn. Call the existing bx r3 veneer instead.
            for off in (0x66A, 0x672, 0x1C099A, 0x1C09E8, 0x1C0ACE, 0x1C122C):
                delta = 0x6A2 - off - 4
                code = struct.pack("<HH", 0xF000 | (delta >> 12 & 2047),
                                   0xF800 | (delta >> 1 & 2047))
                self.cpu.mem_write(ROM + off, code)
        super()._run(addr, arg)

    def _bios(self, cpu, number, user):
        super()._bios(cpu, number, user)
        self.mixer = self.boundary

    def advance(self):
        """Run sequencing on ARM and skip the final, self-modifying PCM render."""
        from unicorn.arm_const import UC_ARM_REG_PC, UC_ARM_REG_SP
        self._run(self.vsync)
        u = self.cpu
        u.emu_start(self.main, self.boundary, count=300_000)
        if u.reg_read(UC_ARM_REG_PC) != self.boundary:
            raise ValueError("Could not reach the Camelot mixer")
        u.reg_write(UC_ARM_REG_SP, 0x03007E00)
        before = u.mem_read(self.buffer, self.channels * 64)
        after = bytearray(before)
        for i in range(0, len(before), 64):
            if before[i] & 0xC7:
                advance_voice(after, i, self.rom, self.block, self.div, self.sequel)
        u.mem_write(self.buffer, bytes(after))
        self.frame += 1
        return before, after


def advance_voice(v, i, rom, block, div, sequel):
    """Advance one frame of ADSR, sample cursor and voice lifetime, without audio."""
    state, kind, right, left, attack, decay, sustain, release, _, level = v[i:i+10]
    pos = _word(v, i + 36) - ROM
    if state & 128:
        if state & 64:
            v[i] = 0
            return
        state = 19 if rom[pos + 3] & 192 else 3
        level = 0
        struct.pack_into("<II", v, i + 24, _word(rom, pos + 12), 0)
        struct.pack_into("<I", v, i + 40, pos + ROM + 16)
    if state & 4:
        v[i+13] = (v[i+13] - 1) & 255
        if v[i+13] in (0, 255):
            v[i] = 0
            return
    elif state & 64:
        level = level + release - 256 if sequel else level * release >> 8
        if level <= v[i+12]:
            level = v[i+12]
            if not level:
                v[i] = 0
                return
            state |= 4
    elif state & 3 == 2:
        level = level * decay >> 8
        if level <= sustain:
            level = sustain
            if level:
                state -= 1
            elif v[i+12]:
                level = v[i+12]
                state |= 4
            else:
                v[i] = 0
                return
    elif state & 3 == 3:
        level += attack
        if level >= 255:
            level = 255
            state -= 1
    v[i], v[i+9] = state, level
    if sequel and max(right, left) * (level + (level >> 3)) < 512:
        return
    remaining, phase, speed = struct.unpack_from("<III", v, i + 24)
    if not remaining or kind & 64:
        v[i+1] |= 64
        return
    step = ONE if kind & 8 else speed * div
    used, phase = divmod(phase + step * block, ONE)
    remaining -= used
    if remaining <= 0:
        if not state & 16:
            v[i] = 0
            return
        size = _word(rom, pos + 12)
        span = size - _word(rom, pos + 8)
        remaining = span - (-remaining % span)
    struct.pack_into("<II", v, i + 24, remaining, phase)
    struct.pack_into("<I", v, i + 40, pos + ROM + 16 + _word(rom, pos + 12) - remaining)


def trace(driver, rom, song, seconds):
    p = Camelot(driver, rom, song)
    positions, pcm = [], []
    peak = idle = 0
    previous = [None] * p.channels
    for frame in range(round(seconds * FPS)):
        before, after = p.advance()
        positions.append(zlib.crc32(p.position()))
        live = 0
        for ch in range(p.channels):
            i = 64 * ch
            status = before[i]
            new = bool(status & 128)
            if not status & 0xC7 or new and status & 64 or not (after[i] & 0xC7 or new):
                if previous[ch] is not None:
                    pcm.append((frame, ch, 0, 0, 0, 0))
                    previous[ch] = None
                continue
            addr = _word(before, i + 36)
            step = ONE if before[i+1] & 8 else _word(before, i + 32) * p.div
            level = after[i+9]
            if p.sequel:
                level += level >> 3
            right, left = (before[i+j] * level >> 9 for j in (2, 3))
            live += bool(left or right)
            current = addr, step, left, right
            if new or previous[ch] != current:
                pcm.append((frame, ch, addr if new or not previous[ch] else -1, step, left, right))
                previous[ch] = current
        peak = max(live, peak)
        if positions[-1] or live or any(s & 0xC7 for s in p.cpu.mem_read(p.cgb, 256)[::64]):
            idle = 0
        else:
            idle += 1
            if idle >= 12:
                break
    p.cpu = None
    return dict(pcm=pcm, psg=p.psg, positions=positions, channels=p.channels, peak=peak,
                reverb=p.reverb, rate=p.rate, song=song, stopped=idle >= 12)


def bounds(data):
    if data["stopped"]:
        return None, len(data["positions"])
    # The GSF lengths are two-pass estimates. The trace includes an extra
    # margin so long introductions and the last few bars can be verified.
    start, end = loop_frames(data, length_tolerance=len(data["positions"]) // 10 + 240)
    if start is None:
        raise ValueError(f"No verified loop for song {data['song']}")
    return start, end


def oscillator(params, hz, limit, unit, units=512):
    """Make one reusable instrument loop, including a full PWM sweep."""
    import math

    _, shape, base, speed, depth, offset = params
    if shape not in (0, 1, 2):
        raise ValueError(f"Unknown oscillator {shape}")
    period = 256 // math.gcd(speed, 256)
    cycles = max(1, round(hz * period / FPS)) if shape == 0 else 1
    # Pick an integral cycle count and the table length together. A table
    # can then repeat indefinitely without a phase discontinuity.
    upper = min(int(units * unit * cycles / limit), round(35000 * cycles / hz))
    lower = min(upper, max(4, round(18000 * cycles / hz)))
    if upper < 2:
        raise ValueError("Oscillator exceeds clock range")

    def error(length):
        units = hz * length / (cycles * unit)
        return abs(round(units) / units - 1)

    if shape == 0:
        lower = max(lower, upper - 80)
    length = min(range(lower, upper + 1), key=error)
    buf = bytearray(length)
    last = 0
    for i in range(length * (2 if shape == 1 else 1)):
        phase = ((i + int(shape != 0)) * cycles % length) / length
        if shape == 0:
            # Camelot increments the pulse LFO before mixing each block.
            m = ((1 + i * period // length) * speed + offset) % 256
            duty = (base + min(m, 256 - m) * depth / 256) / 256
            value = 64 if phase < duty else -64
        elif shape == 1:
            # Fold the two ramps and integrate with half of the last sample.
            last = int(phase * 256) - 112 - (int(phase * 64) & 31) + (last >> 1)
            value = last >> 1
        else:
            value = int(phase * 512) - 128 if phase < 0.5 else 384 - int(phase * 512)
        buf[i % length] = max(-128, min(127, value)) & 255
    return bytes(buf), 0, length / (64 * cycles)


def encode(rom, data):
    """One chip, dry voices and two delayed copies per voice."""
    import math

    start, end = bounds(data)
    scale = data["rate"] / ONE
    limits, owners, synth = {}, {}, {}
    maximum = 0
    for frame, ch, addr, step, left, right in data["pcm"]:
        if frame >= end:
            break
        if addr > 0:
            owners[ch] = frame, addr
            if _word(rom, addr - ROM + 12) == 0:
                synth[addr] = rom[addr-ROM+16:addr-ROM+22]
        if addr:
            on, source = owners[ch]
            if source in synth:
                limits[on, ch] = max(limits.get((on, ch), 0), step)
            else:
                maximum = max(maximum, step)
    rate = max(44100, math.ceil(maximum * scale * 1.001))
    writer = C352Writer(rate)
    bank, factors, events = {}, {}, []
    count = data["channels"]
    for frame, ch, addr, step, left, right in data["pcm"]:
        if frame >= end:
            break
        patch = None
        if addr > 0:
            if addr in synth:
                params = synth[addr]
                key = params, step, limits[frame, ch]
                if key not in bank:
                    bank[key] = oscillator(params, step * scale / 64,
                                           limits[frame, ch] * scale / 64, rate / 65536, 65535)
                pcm, loop, factors[ch] = bank[key]
            else:
                if addr not in bank:
                    bank[addr] = wave(rom, addr)
                pcm, loop, _ = bank[addr]
                factors[ch] = 1
            patch = pcm, loop
        hz = factors[ch] * step * scale if addr else 0
        l, r = left / 128, right / 128
        if count == 8:
            taps = ((0, l, r), (1, l*0.25, r*0.25), (5, r*0.25, l*0.25))
        else:
            # Collapse the staggered early reflections to one stereo tap.
            taps = ((0, l, r), (2/3, r*0.25, r*0.25),
                    (3.5, max(0, l*0.4140625-r/16), max(0, r*0.4140625-l/16)))
        for i, (delay, vl, vr) in enumerate(taps):
            if frame + delay < end:
                events.append((ticks(frame+delay), ch+i*count, patch, hz, vl, vr))
    for t, ch, patch, hz, left, right in sorted(events, key=lambda ev: ev[0]):
        if not hz:
            writer.note_off(t, ch)
        elif patch:
            writer.note_on(t, ch, *patch, hz, left, right)
        else:
            writer.update(t, ch, hz, left, right)
    # The two sets initialize the PSG but never trigger a hardware voice.
    psg = GbaPsg(writer)
    for frame, addr, size, value in data["psg"]:
        if frame < end:
            psg.write(ticks(frame), addr, size, value)
    if psg.triggers or psg.warnings:
        raise ValueError("Unexpected hardware PSG part in Golden Sun")
    raw = writer.finish(ticks(end), None if start is None else ticks(start),
                        gain_db=5 if count == 8 else 3)
    return raw, dict(peak=data["peak"], voices=3*count, psg=0, synth=len(synth), samples=writer.sample_count,
                     clock=writer.clock, cents=round(writer.max_pitch_error_cents, 3))


GAMES = {
    "AGSE": ("Golden Sun", "黄金の太陽 開かれし封印", "Ougon no Taiyou - Hirakareshi Fuuin", "2001-08-01"),
    "AGFE": ("Golden Sun - The Lost Age", "黄金の太陽 失われし時代", "Ougon no Taiyou - Ushinawareshi Jidai", "2002-06-28"),
}


def tracks(folder, lib):
    driver, _ = library(lib)
    names = json.loads(Path(__file__).with_name("golden_titles.json").read_text("utf8"))[driver.code]
    selections = {}
    for mini in folder.glob("*.minigsf"):
        song, tags = read_song(mini, driver, lib.name)
        if song in selections:
            raise ValueError(f"Duplicate Golden Sun song {song}")
        selections[song] = duration(tags)
    if set(selections) != {num for num, _, _ in names} or len(selections) != len(names):
        raise ValueError(f"Expected the complete {driver.code} GSF set")
    return [(lib, s, selections[s] * 1.06 + 3, en, ja) for s, en, ja in names]


def convert(task):
    lib, song, seconds, en, ja = task
    driver, rom = library(lib)
    data = trace(driver, rom, song, seconds)
    raw, info = encode(rom, data)
    return song, en, ja, raw, info


def notes(code, songs):
    import textwrap
    from package_txt import song_list

    name, _, jp, date = GAMES[code]
    lines = [
        "*" * 47,
        "* VGM music package                           *",
        "* http://vgmrips.net/                         *",
        "*" * 47,
        f"Game name:           {name}",
        f"Japanese title:      {jp}",
        "System:              Nintendo Game Boy Advance",
        "Sound hardware:      Namco C352",
        "",
        "Music author:        Motoi Sakuraba",
        "Sound program:       Camelot Software Planning",
        "Game developer:      Camelot Software Planning",
        "Game publisher:      Nintendo",
        f"Game release date:   {date} (Japan)",
        "",
        "Package created by:  denjhang",
        "Package version:     1.00",
        "",
        "Music in Nintendo Music order, plus extras",
        *song_list(songs),
        "", "", "Notes:", "",
    ]
    for para in (
        f"Source: {code} US GSF set by CaitSith2, tagged by Mouser X. The image shows the US title screen.",
        "The main program follows Nintendo Music. Supplemental tracks follow the main program. "
        "The Sanctum jingle assignments for IDs 82, 84, 87 and 88 are provisional.",
        "The original Camelot sequencer controls individual instruments. One C352 plays "
        "PCM samples and looping wavetables for pulse, saw and triangle instruments. "
        "Two quieter taps per voice approximate the original stereo reverb. "
        "Use a VGM player with C352 interpolation enabled.",
        "Technical references: PascalPixel's Alchemy reconstruction and ipatix's agbplay. "
        "Both the instruments and the music events come from the supplied GSF library.",
    ):
        lines.extend(textwrap.wrap(para, 47) + [""])
    return "\r\n".join(lines).encode("ascii")


def package(code, results, cover, tag):
    game, local, _, date = GAMES[code]
    files, rows = {}, []
    for index, (song, en, ja, raw, _) in enumerate(results, 1):
        note = f"{code} ID {song}. Camelot driver. Namco C352 instrument playback."
        note += " Approximate stereo delay."
        if song in (82, 84, 87, 88):
            note += " Provisional Sanctum jingle assignment."
        if index > (54 if code == "AGSE" else 94):
            note += " Supplementary track, editorial title."
        fields = [en, ja, game, local, "Nintendo Game Boy Advance", "ゲームボーイアドバンス",
                  "Motoi Sakuraba", "桜庭統", date, "denjhang", note]
        vgm = tag(raw[:20 + _word(raw, 20)], fields)
        stem = format(index, "02" if code == "AGSE" else "03") + " " + en
        files[stem + ".vgm"] = vgm
        rows.append((stem + ".vgz", vgm))
    files[game + ".m3u"] = "".join(f + "\r\n" for f in files).encode("ascii")
    files[game + ".txt"] = notes(code, rows)
    files[game + ".png"] = cover
    return files


def build(source, covers, tag, jobs):
    if not 1 <= jobs <= 32:
        raise ValueError("--jobs must be between 1 and 32")
    sources = [source]
    if source.is_dir() and not list(source.glob("*.gsflib")):
        sources = sorted(source.glob("Golden Sun*.7z"), key=lambda f: "Lost Age" in f.name)
    if not sources:
        raise ValueError("Expected Golden Sun GSF archives or an extracted set")
    result = {}
    for path in sources:
        with tempfile.TemporaryDirectory() as tmp:
            folder = path
            if path.is_file():
                folder = Path(tmp)
                subprocess.run(["tar", "-xf", str(path.resolve()), "-C", tmp,
                                "*.gsflib", "*.minigsf"], check=True)
            libs = list(folder.glob("*.gsflib"))
            if len(libs) != 1:
                raise ValueError(f"Expected a single Golden Sun library in {path}")
            driver, _ = library(libs[0])
            code = driver.code
            game = GAMES[code][0]
            if game in result:
                raise ValueError(f"Duplicate archive for {game}")
            cover = (covers / (code + ".png")).read_bytes()
            tasks = tracks(folder, libs[0])
            if jobs == 1:
                result[game] = package(code, map(convert, tasks), cover, tag)
            else:
                with ProcessPoolExecutor(jobs) as pool:
                    result[game] = package(code, pool.map(convert, tasks), cover, tag)
    return result
