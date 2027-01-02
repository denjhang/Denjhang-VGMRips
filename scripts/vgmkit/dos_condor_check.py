#!/usr/bin/env python3
"""Audit The Return of the Condor Heroes (DOS, one OPL3 plus opening DAC).

Usage: python dos_condor_check.py GAME_DIRECTORY PACKAGE.zip [--json]
Reads the local game's XMIDI, instrument banks, driver tuning table and WAV.
Verifies gates, pairs, attack patches, levels, pitch changes and the DAC stream.
This is a command audit, not a measurement of analog sound or release tails.
"""
import argparse
from collections import Counter, deque
from dataclasses import dataclass, field
import gzip
from io import BytesIO
from itertools import accumulate
import json
from pathlib import Path
import re
import struct
import sys
import wave
import zipfile
import zlib


LIMIT = 32 * 1024 * 1024
PAIRS = (0, 1, 2, 9, 10, 11)
SIGNATURE = b"ChiTon UNIT v2.0"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def word(b, offset):
    return struct.unpack_from("<I", b, offset)[0]


def samples(tick):
    return (735 * tick + 1) // 2


def sources(game):
    data = (game / "EAGLE.MID").read_bytes()
    require(data.startswith(SIGNATURE), "bad EAGLE.MID header")
    pos = len(SIGNATURE)
    songs = []
    while data[pos:pos+4] == b"FORM":
        cat = pos + 8 + int.from_bytes(data[pos+4:pos+8], "big")
        require(data[pos+8:pos+12] == b"XDIR" and data[cat:cat+4] == b"CAT ",
                "bad XMIDI directory")
        end = cat + 8 + int.from_bytes(data[cat+4:cat+8], "big")
        require(data[cat+8:cat+12] == b"XMID" and end <= len(data), "bad XMIDI size")
        songs.append(data[pos:end])
        pos = end
    require(len(songs) == 16, "expected 16 songs in EAGLE.MID")
    require(data[pos:] == struct.pack("<16IH", *accumulate(map(len, songs)), len(songs)),
            "bad EAGLE.MID index")
    with (game / "EAGLE.SND").open("rb") as src:
        require(src.read(16) == SIGNATURE, "bad EAGLE.SND header")
        with wave.open(src, "rb") as wav:
            require(wav.getparams()[:3] == (1, 1, 11025), "unexpected opening WAV format")
            count = wav.getnframes()
            pcm = wav.readframes(count)
            require(count == len(pcm) > 0, "truncated opening WAV")
    return songs, pcm


def instruments(path):
    data = path.read_bytes()
    patches = {}
    for pos in range(0, len(data), 6):
        code = struct.unpack_from("<H", data, pos)[0]
        if code == 0xffff:
            return patches
        start = word(data, pos+2)
        size = struct.unpack_from("<H", data, start)[0]
        require(size in (14, 25) and start + size <= len(data), "invalid FM patch")
        patches[code] = data[start:start+size]
    raise ValueError("missing bank terminator")


@dataclass
class Note:
    start: int
    stop: int
    code: int
    key: int
    bend: int
    velocity: int
    pan: int
    wheel: list = field(default_factory=list)


def parse_xmi(data):
    base = data.index(b"EVNT") + 8
    size = int.from_bytes(data[base-4:base], "big")
    require(base + size <= len(data), "short EVNT chunk")
    stream = BytesIO(data[base:base+size])

    def get(n=1):
        b = stream.read(n)
        require(len(b) == n, "truncated event")
        return b

    def var():
        n = 0
        for _ in range(5):
            v = get()[0]
            n = n * 128 + (v & 127)
            if v < 128:
                return n
        raise ValueError("bad variable length")

    notes = []
    patches = [0] * 16
    bends = [8192] * 16
    pan = [64] * 16
    voices = [[] for _ in range(16)]
    tick = events = 0
    while True:
        op = get()[0]
        channel = op & 15
        kind = op >> 4
        if op < 128:
            tick += op
        elif op == 255:
            meta = get()[0]
            get(var())
            if meta == 47:
                break
        elif kind == 9:
            key, velocity = get(2)
            duration = var()
            require(key < 128 and 0 < velocity < 128 and duration, "invalid note")
            code = 0x7f00 + key if channel == 9 else patches[channel]
            note = Note(tick, tick + duration, code, key, bends[channel], velocity, pan[channel])
            notes.append(note)
            voices[channel].append(note)
        elif kind == 12:
            patches[channel] = get()[0]
        elif kind == 11:
            control, value = get(2)
            require(control not in (6, 7, 11, 64), "unexpected bend, volume or sustain control")
            if control == 10:
                pan[channel] = value
        elif kind == 14:
            lo, hi = get(2)
            require(lo < 128 and hi < 128, "bad bend value")
            events += 1
            bends[channel] = lo + 128 * hi
            voices[channel] = [n for n in voices[channel] if n.stop > tick]
            for n in voices[channel]:
                n.wheel.append((tick, bends[channel]))
        else:
            raise ValueError(f"unexpected XMIDI event {op:#x}")
    require(notes and all(n.stop <= tick for n in notes), "XMIDI ends with held keys")
    return notes, tick, events


def pitch(table, note, patch, bend):
    # SBPRO2.MDI uses the fixed note for drums and a signed transpose
    # for melodic patches. Its pitch wheel spans two semitones each way.
    key = patch[2] if note.code >= 0x7f00 else note.key + struct.unpack_from("b", patch, 2)[0]
    key -= 12
    while key < 0:
        key += 12
    while key >= 96:
        key -= 12
    fine = (256 * key + 2 * ((bend - 8192) >> 5) + 8) >> 4
    while fine < 0:
        fine += 192
    while fine >= 8 * 192:
        fine -= 192
    octave, offset = divmod(fine, 192)
    number = table[offset]
    octave -= int(number >= 0)
    if octave < 0:
        number >>= 1
        octave = 0
    return octave << 10 | (number & 1023)


def check_patch(regs, channel, patch, note, driver):
    """Follow SBPRO2's patch layout, carrier masks and 16-level velocity curve."""
    port, slot = divmod(channel, 9)
    algorithm = (patch[8] & 1) | ((patch[8] >> 6) & 2)
    velocity = driver[0xc27 + (note.velocity >> 3)]
    routing = 0x20 if note.pan <= 27 else 0x10 if note.pan >= 100 else 0x30
    for section in range((len(patch)-3) // 11):
        mask = driver[0xd27 + 4 * section + algorithm] if len(patch) == 25 else 2 | (algorithm & 1)
        feedback = patch[8] & 15 if not section else algorithm >> 1
        require(regs[256*port + 0xc0 + slot + 3*section] == routing | feedback,
                f"routing or feedback mismatch on channel {channel}")
        opbase = 256 * port + ((slot + 3 * section) // 3) * 8 + slot % 3
        for index in (0, 1):
            pos = 3 + 11 * section + 6 * index
            level = patch[pos+1]
            if mask & (1 << index):
                level = (level & 192) | (63 - ((63 - (level & 63)) * velocity // 127))
            require(regs[opbase + 0x40 + 3*index] == level,
                    f"operator level mismatch on channel {channel}")
            for offset, reg in ((0, 0x20), (2, 0x60), (3, 0x80), (4, 0xe0)):
                addr = opbase + reg + 3 * index
                require(regs[addr] == patch[pos+offset],
                        f"patch mismatch at register {addr:#x}: {regs[addr]} vs {patch[pos+offset]}")


def header(raw):
    require(len(raw) >= 0x60 and raw[:4] == b"Vgm " and word(raw, 4)+4 == len(raw), "bad VGM")
    start, end = 52 + word(raw, 52), 20 + word(raw, 20)
    require(0x60 <= start < end <= len(raw)-12 and raw[end:end+4] == b"Gd3 "
            and end+12+word(raw, end+8) == len(raw), "invalid GD3 extent")
    fields = raw[end+12:].decode("utf-16-le").split("\0")
    require(len(fields) == 12 and not fields[-1], "invalid GD3 fields")
    match = re.match(r"EAGLE\.(MID|SND) item ([0-9]+)\.", fields[10])
    require(match, "missing EAGLE source in GD3 Notes")
    return match[1], int(match[2]), start, end


def check_pcm(raw, start, end, pcm):
    count = len(pcm)
    require(word(raw, 0x2c) == 7670454 and not word(raw, 0x5c), "expected one YM2612")
    require(not word(raw, 28) and not word(raw, 32), "opening should not loop")
    require(raw[start:start+3] == b"\x67\x66\0" and word(raw, start+3) == count,
            "wrong PCM data block")
    start += 7
    require(raw[start:start+count] == pcm, "opening samples differ from the WAV")
    start += count
    # Pan both outputs, center and enable DAC, seek to byte zero.
    setup = bytes.fromhex("53 b6 c0 52 2a 80 52 2b 80 e0 00 00 00 00")
    require(raw[start:start+len(setup)] == setup, "incorrect DAC setup")
    start += len(setup)
    require(raw[start:start+count] == b"\x84" * count and word(raw, 24) == count * 4,
            "expected one DAC write every four samples")
    require(raw[start+count:end] == bytes.fromhex("52 2a 80 52 2b 00 66"), "bad DAC end")
    return dict(pcm_bytes=count, samples=4*count)


def check_fm(raw, start, end, item, source, banks, driver):
    table = struct.unpack_from("<192h", driver, 0x7fd)
    notes, last, events = parse_xmi(source)
    require(word(raw, 0x5c) == 14318180 and not word(raw, 0x2c), "expected one YMF262")
    total, loop, length = struct.unpack_from("<III", raw, 24)
    music = samples(last + 1)
    if item == 11:
        require(loop == length == 0 and total >= music + 22050, "victory tail cut or looped")
    else:
        require(loop and total == length == music, "bad loop duration")
    regs = bytearray(512)
    held = {}
    widths = Counter()
    pos = start
    time = index = updates = changes = peak = switches = 0
    initial = pending = None
    last_release = 0
    while pos < end:
        if loop and pos == loop + 28:
            require(not time and not index and regs[0x105] == 1 and switches == 1,
                    "loop omits lead-in or includes initialization")
            initial = regs[0x104]
        op = raw[pos]
        pos += 1
        if pending is not None:
            require(op in (0x5e, 0x5f), "incomplete pitch write")
        if op == 0x66:
            break
        if 0x70 <= op <= 0x7f:
            time += op - 0x6f
            continue
        require(pos + 2 <= end, "short VGM command")
        low, value = raw[pos:pos+2]
        pos += 2
        if op == 0x61:
            time += low + 256 * value
            continue
        require(op in (0x5e, 0x5f), "unexpected register write")
        port = op - 0x5e
        reg = 256 * port + low
        if pending is not None:
            require(reg == pending, "pitch write missing its matching key register")
            pending = None
        require(time == samples((time * 2 + 367) // 735) and time <= samples(last),
                f"write outside the XMIDI timeline at {time}")
        if 0xa0 <= low <= 0xa8:
            pending = reg + 16
        if reg == 0x104:
            require(value < 64, "invalid pair mask")
            for bit, ch in enumerate(PAIRS):
                if (value ^ regs[reg]) & (1 << bit):
                    require(ch not in held and ch+3 not in held, "switched a live pair")
            switches += 1
        elif 0xb0 <= low <= 0xb8:
            slot = low - 0xb0
            ch = port * 9 + slot
            paired = slot < 6 and bool(regs[0x104] & (1 << (port*3 + slot%3)))
            if value & 32:
                require(regs[0x105] == 1 and not regs[0xbd] & 32, "invalid melodic mode")
                require(not paired or slot < 3, "attack on a paired secondary channel")
                freq = (value & 31) * 256 + regs[reg-16]
                if ch in held:
                    stop, wheel, previous = held[ch]
                    require(wheel and wheel.popleft() == (time, freq), f"wrong bend at {time}")
                    changes += int(previous != freq)
                    updates += 1
                else:
                    require(index < len(notes), "extra attack")
                    note = notes[index]
                    index += 1
                    require(time == samples(note.start), f"wrong attack time for note {index}")
                    preferred = banks[0][note.code]
                    patch = preferred if paired or len(preferred) == 14 else banks[1][note.code]
                    require((len(patch) == 25) == paired, "incompatible instrument type")
                    check_patch(regs, ch, patch, note, driver)
                    widths[4 if paired else 2] += 1
                    widths["fallback"] += int(patch is not preferred)
                    target = pitch(table, note, patch, note.bend)
                    require(freq == target, f"note {index} frequency {freq}, expected {target}")
                    stop = samples(note.stop)
                    wheel = deque((samples(t), pitch(table, note, patch, v)) for t, v in note.wheel)
                held[ch] = (stop, wheel, freq)
                occupied = sum(1 + (c in PAIRS and (regs[0x104] >> PAIRS.index(c)) & 1)
                               for c in held)
                peak = max(peak, occupied)
                require(occupied <= 18, "channel overflow")
            elif ch in held:
                stop, wheel, freq = held.pop(ch)
                require(stop == time and not wheel, f"unexpected release at {time}")
                last_release = time
        regs[reg] = value
    else:
        raise ValueError("missing end marker")
    require(pos == end and total == time and not held, "bad end state")
    require(index == len(notes), "missing attacks")
    require(not loop or initial == regs[0x104], "loop mask was not restored")
    return dict(notes=index, two_op=widths[2], four_op=widths[4], fallback=widths["fallback"],
                peak_slots=peak, pair_changes=switches-1, wheel_events=events,
                pitch_writes=updates, pitch_changes=changes, samples=total,
                first_attack=samples(notes[0].start), last_release=last_release,
                tail=total-music)


def audit(game, archive):
    songs, pcm = sources(game)
    banks = [instruments(game / name) for name in ("SAMPLE.OPL", "SAMPLE.AD")]
    driver = (game / "SBPRO2.MDI").read_bytes()
    require(len(driver) >= 0xd2f, "truncated SBPRO2.MDI")
    rows = []
    expected = {("MID", i) for i in range(len(songs))} | {("SND", 0)}
    with zipfile.ZipFile(archive) as z:
        for file in z.infolist():
            if not file.filename.lower().endswith(".vgz"):
                continue
            try:
                require(file.file_size <= LIMIT + 65536, "oversized VGZ")
                with z.open(file) as stream, gzip.GzipFile(fileobj=stream) as gz:
                    raw = gz.read(LIMIT+1)
                require(len(raw) <= LIMIT, "oversized VGM")
                kind, i, start, end = header(raw)
                require((kind, i) in expected, "unexpected or repeated track")
                expected.remove((kind, i))
                if kind == "MID":
                    row = check_fm(raw, start, end, i, songs[i], banks, driver)
                else:
                    row = check_pcm(raw, start, end, pcm)
                rows.append(dict(file=file.filename, kind=kind, item=i, **row))
            except (ValueError, KeyError, struct.error) as exc:
                raise ValueError(f"{file.filename}: {exc}") from exc
    require(not expected, f"missing tracks: {sorted(expected)}")
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game", type=Path)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    try:
        rows = audit(args.game, args.archive)
    except (ValueError, OSError, EOFError, struct.error, RuntimeError, wave.Error,
            zlib.error, zipfile.BadZipFile) as exc:
        sys.exit(f"Check failed: {exc}")
    totals = Counter()
    for row in rows:
        totals.update({k: v for k, v in row.items() if isinstance(v, int)
                       and k not in ("item", "first_attack", "last_release", "peak_slots")})
    totals["peak_slots"] = max(r.get("peak_slots", 0) for r in rows)
    if args.json:
        print(json.dumps(dict(tracks=rows, totals=totals), indent=2))
    else:
        for row in rows:
            print(row["file"], {k: v for k, v in row.items() if k != "file"})
        print("OK:", dict(totals))


if __name__ == "__main__":
    main()
