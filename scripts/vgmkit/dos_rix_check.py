#!/usr/bin/env python3
"""Cross-check a Richman 2 DOS VGM ZIP against a local installation.

Example: python dos_rix_check.py "Richman II" pack.zip [--json]
Checks onset times and channels, including rhythm mode and a loop replay.
Does not check pitch, instruments, envelopes or rendered audio.
"""
import argparse
import gzip
import json
from pathlib import Path
import re
import struct
import sys
import zipfile
import zlib


LOOPED = {f"RICH{k}.RIX" for k in "LMNOQTUWZ"}
SOURCES = {"SS.MUS"} | {f"RICH{k}.RIX" for k in "ABCDEFGHLMNOPQRSTUVWXYZ"}
LIMIT = 32 * 1024 * 1024
PIT_RATE = 14318180
FRAME_RATE = 17000 * 12 * 44100
DRUM_BASE = 9  # Keep five rhythm voices distinct from all nine melodic voices.


def require(condition, message):
    if not condition:
        raise ValueError(message)


def frame(tick):
    return (tick * FRAME_RATE + PIT_RATE // 2) // PIT_RATE


def irq(delay, phase):
    # Driver decrements the delay by 14,14,15,14 in turn. Invert its
    # cumulative decrement floor((57*ticks + phase_bias)/4).
    return (4 * delay - (phase + 1) % 4 + 56) // 57


def read_rix(path):
    require(path.stat().st_size <= 65536 + 71, "oversize source")
    data = path.read_bytes()
    if path.name.upper() == "SS.MUS":
        # Seven-byte wrapper and a 64-byte prefix before the RIX header.
        require(len(data) > 71 and int.from_bytes(data[5:7], "little") == len(data) - 7,
                "invalid SS.MUS length")
        data = data[71:]
    require(len(data) >= 22 and data[:2] == b"\xaa\x55" and data[2] in (0, 1),
            "invalid RIX header")
    bank, start = struct.unpack_from("<H2xH", data, 8)
    require(bank == 20 and bank < start < len(data) and (start - bank) % 64 == 0,
            "invalid instrument or event offset")
    require(len(data) % 2 == 0 and data[-2:] == b"\0\x80", "missing RIX end")
    rhythm = bool(data[2])
    delay = 0
    notes, reserved = [], []
    for pos in range(start, len(data) - 2, 2):
        value, op = data[pos:pos + 2]
        if op < 0x80:
            delay += value + 256 * op
        elif op == 0x80:
            raise ValueError("premature RIX end")
        elif op >> 4 == 0xc:
            ch = op & 15
            require(ch < (11 if rhythm else 9), f"invalid channel at {pos:#x}")
            if value:
                voice = DRUM_BASE + ch - 6 if rhythm and ch >= 6 else ch
                notes.append((delay, voice))
        elif op >> 4 not in (9, 10, 11):
            # Reserved commands do not contribute delay or note onsets.
            reserved.append(pos)
    require(notes and delay, "empty RIX sequence")
    return notes, delay, reserved


def read_vgm(data):
    def word(pos):
        return struct.unpack_from("<I", data, pos)[0]

    require(len(data) >= 0x54 and data[:4] == b"Vgm " and word(4) + 4 == len(data),
            "invalid VGM header or file length")
    require(word(0x50) == 3579545, "expected a single 3579545 Hz YM3812")
    pos = 0x34 + word(0x34)
    end = 0x14 + word(0x14)
    require(0x54 <= pos < end <= len(data) - 12 and data[end:end+4] == b"Gd3 "
            and end + 12 + word(end+8) == len(data), "invalid GD3 extent")
    fields = data[end+12:].decode("utf-16-le").split("\0")
    require(len(fields) == 12 and not fields[-1], "expected 11 GD3 strings")
    match = re.match(r"(RICH[A-Z]\.RIX|SS\.MUS)\.", fields[10], re.I)
    require(match, "missing source filename at start of GD3 Notes")
    loop = 0x1c + word(0x1c) if word(0x1c) else None
    split = None
    writes = []
    time = 0
    while pos < end:
        op = data[pos]
        if pos == loop:
            require(op == 0x5a and (not writes or writes[-1][0] < time),
                    "loop splits an IRQ or starts on a wait")
            split = len(writes)
        pos += 1
        if op == 0x66:
            break
        if op in (0x5a, 0x61):
            require(pos + 2 <= end, "short VGM command")
            a, b = data[pos:pos+2]
            pos += 2
            if op == 0x61:
                time += a + 256 * b
            else:
                writes.append((time, a, b))
        elif 0x70 <= op <= 0x7f:
            time += op - 0x6f
        elif op in (0x62, 0x63):
            time += 735 if op == 0x62 else 882
        else:
            raise ValueError(f"unexpected VGM command at {pos-1:#x}")
    else:
        raise ValueError("missing VGM end")
    require(pos == end and writes and time == word(0x18), "invalid VGM end or timeline")
    require(loop is None or split is not None, "invalid loop pointer")
    length = time - writes[split][0] if split is not None else 0
    require(length == word(0x20), "loop sample count mismatch")
    return match[1].upper(), writes, split, length, time


def onsets(writes, regs):
    for time, reg, value in writes:
        old = regs[reg]
        regs[reg] = value
        if reg == 0xbd and value & 0x20:
            rising = value & ~(old if old & 0x20 else 0)
            for offset in range(5):
                if rising & (16 >> offset):
                    yield time, DRUM_BASE + offset
        elif 0xb0 <= reg <= 0xb8 and (reg < 0xb6 or not regs[0xbd] & 0x20):
            if value & ~old & 0x20:
                yield time, reg - 0xb0


def check_track(path, writes, split, length, total):
    notes, delay, reserved = read_rix(path)
    loop = path.name.upper() in LOOPED
    require(loop == (split is not None), "wrong loop mode")
    # Accumulate one full phase period. The end interrupt does not
    # advance the delay counter. Each new pass starts one IRQ later.
    phase = ticks = passes = 0
    expected = []
    while True:
        expected.extend((ticks + irq(d, phase), ch) for d, ch in notes)
        last = irq(delay, phase)
        ticks += last + 1
        passes += 1
        phase = (phase + last) % 4
        if not loop or phase == 0:
            break
        require(passes < 4, "delay phase did not return")
    state = bytearray(256)
    previous = -1
    for time, _, _ in writes:
        if time != previous:
            tick = (time * PIT_RATE + FRAME_RATE // 2) // FRAME_RATE
            require(time == frame(tick), f"register write off the IRQ grid at sample {time}")
            previous = time
    if loop:
        require(length == frame(ticks), f"expected a {frame(ticks)}-sample loop")
        start = writes[split][0]
        require(start < length and all(t < total for t, _, _ in writes), "loop outside period")
        # The stored stream also includes the start of the next pass.
        # Replaying its loop must trigger the same notes from the final state.
        body = writes[split:]
        actual = list(onsets(writes[:split], state))
        first = list(onsets(body, state))
        require(first == list(onsets(body, state)), "key states diverge on loop replay")
        actual.extend(first)
        require(len(first) == len(expected), "unexpected loop trigger count")
        # Convert absolute ticks once, including the repeated prefix.
        # Rounding the two durations separately can shift a trigger by a sample.
        expected += [(t + ticks, c) for t, c in expected if frame(t) < start]
    else:
        require(writes[-1][0] <= frame(ticks - 1), "writes after RIX end")
        require(total >= frame(ticks - 1), "VGM ends before the RIX end")
        actual = list(onsets(writes, state))
    require(len(actual) == len(expected), f"{len(actual)} triggers, expected {len(expected)}")
    for i, (got, (tick, ch)) in enumerate(zip(actual, expected), 1):
        want = (frame(tick), ch)
        require(got == want, f"trigger {i} (sample, channel) {got}, expected {want}")
    drums = sum(ch >= DRUM_BASE for _, ch in notes)
    return dict(melodic=len(notes)-drums, drums=drums, one_pass=len(notes),
                passes=passes, stored=len(actual), samples=total, loop_samples=length,
                reserved_offsets=reserved)


def check_zip(directory, archive):
    local = {p.name.upper(): p for p in directory.iterdir() if p.is_file()}
    missing = SOURCES - local.keys()
    require(not missing, "missing local sources: " + ", ".join(sorted(missing)))
    rows = []
    seen = set()
    with zipfile.ZipFile(archive) as zf:
        for item in zf.infolist():
            name = item.filename
            if not name.lower().endswith((".vgm", ".vgz")):
                continue
            try:
                require(item.file_size <= LIMIT + 65536, "oversize ZIP member")
                with zf.open(item) as stream:
                    if name.lower().endswith(".vgz"):
                        with gzip.GzipFile(fileobj=stream) as gz:
                            data = gz.read(LIMIT + 1)
                    else:
                        data = stream.read(LIMIT + 1)
                require(len(data) <= LIMIT, "VGM exceeds 32 MiB")
                source, *args = read_vgm(data)
                require(source in SOURCES and source not in seen, f"unknown or duplicate {source}")
                rows.append(dict(name=name, source=source, **check_track(local[source], *args)))
                seen.add(source)
            except (ValueError, OSError, EOFError, zlib.error, zipfile.BadZipFile) as exc:
                raise ValueError(f"{name}: {exc}") from exc
    require(seen == SOURCES, "missing tracks: " + ", ".join(sorted(SOURCES - seen)))
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    try:
        rows = check_zip(args.directory, args.archive)
    except (OSError, ValueError, RuntimeError, zipfile.BadZipFile) as exc:
        sys.exit(f"Check failed: {exc}")
    if args.json:
        print(json.dumps(rows, indent=2))
    else:
        print("Source     Melodic Drums OnePass Passes Stored LoopSamples  Track")
        for row in rows:
            print("{source:10} {melodic:7} {drums:5} {one_pass:7} {passes:6} {stored:6} "
                  "{loop_samples:11}  {name}".format(**row))
            if row["reserved_offsets"]:
                print("  Reserved command offsets:", *map(hex, row["reserved_offsets"]))
        print(f"OK: {len(rows)} tracks, {len(LOOPED)} loops, "
              f"{sum(r['one_pass'] for r in rows)} triggers across single passes")


if __name__ == "__main__":
    main()
