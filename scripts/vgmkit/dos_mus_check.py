"""Audit The Deer and the Cauldron OPL2 captures with local MUS/SND files.

Pass the original DOS directory and a ZIP, VGM/VGZ, or directory of captures.
Use --raw for untagged test files named after their source, e.g. LU24.vgm.
All verification runs without the original executable or an emulator.
"""
import argparse
from collections import Counter
from functools import lru_cache
import gzip
import json
from pathlib import Path
import re
import struct
import sys
import zipfile

HZ = 14_318_180
SCALE = 12 * 2048 * 44100
SINGLE = {"LU19A", "LU19B", "LU19C"}
DRUMS = ("bass_drum", "snare", "tom", "cymbal", "hi_hat")
MOD = (0, 1, 2, 8, 9, 10, 16, 17, 18)


def check(ok, why):
    if not ok:
        raise ValueError(why)


def word(data, offset):
    return struct.unpack_from("<H", data, offset)[0]


def dword(data, offset):
    return struct.unpack_from("<I", data, offset)[0]


def sample(tick):
    return (tick * SCALE + HZ // 2) // HZ


def score(data):
    """Read AdLib MUS in driver IRQ time, including each integer delay."""
    check(data[:2] == b"\x01\x00" and dword(data, 42) == len(data) - 70,
          "invalid MUS header or payload size")
    check(data[36] == 240 and data[58] in (0, 1), "unexpected MUS timebase or mode")
    tempo, pos, status = word(data, 60), 70, 0
    check(tempo > 0 and data[pos] == 0, "unexpected tempo or initial delay")
    # The driver sets the initial countdown to at least one. On IRQ0 it
    # decrements nonzero counters, only dispatching on a subsequent IRQ.
    tick = 1 + 140 // tempo
    events = []
    count = 0
    while pos < len(data):
        delay = data[pos]
        pos += 1
        while delay == 0xf8:
            count += 1
            delay = data[pos]
            pos += 1
            if delay == 0xf8:
                tick += 1 + (240 * 140) // tempo
            else:
                delay += 240
        if delay:
            tick += 1 + ((delay * 140) & 0xffff) // tempo
        count += 1
        if data[pos] & 128:
            status = data[pos]
            pos += 1
        if status == 0xfc:
            check(pos == len(data) and count == dword(data, 46), "bad MUS end or event count")
            return tick, events
        if status == 0xf0:
            check(data[pos:pos + 5] == b"\x7f\x00\x01\x00\xf7", "unexpected MUS tempo change")
            pos += 5
            continue
        op, channel = divmod(status, 16)
        check(op in (8, 9, 10, 12, 14) and channel < (11 if data[58] else 9),
              f"unsupported MUS status {status:#x} at {pos}")
        # A0 is a one-byte channel volume in this driver.
        end = pos + (1 if op in (10, 12) else 2)
        arg = data[pos:end]
        check(len(arg) == end - pos and max(arg) < 128, f"bad MUS data at {pos}")
        events.append((tick, channel, op, arg))
        pos = end
    raise ValueError("missing MUS end")


def patches(data):
    count, start = word(data, 2), word(data, 4)
    check(start == 6 + count * 9 and start + count * 56 == len(data), "invalid SND bank")
    return [tuple((data[i + op * 26:i + op * 26 + 26:2], data[i + 52 + 2 * op] & 3)
                  for op in (0, 1)) for i in range(start, len(data), 56)]


def slots(ch, rhythm):
    if rhythm and ch > 6:
        return ((20, 18, 21, 17)[ch - 7],)
    return MOD[ch], MOD[ch] + 3


def patch_values(bank, channel, rhythm, volume):
    """Return (20,40,60,80,E0) per operator, and C0 for paired operators."""
    result = []
    offsets = slots(channel, rhythm)
    for i in range(len(offsets)):
        p, wave = bank[i]
        velocity = volume if i == len(offsets) - 1 else 127
        tl = 63 - ((63 - (p[8] & 63)) * velocity * 2 + 127) // 254
        flags = sum(bit for bit, n in ((128, 9), (64, 10), (32, 5), (16, 11)) if p[n])
        result.extend((flags | (p[1] & 15), ((p[0] & 3) << 6) | tl,
                       ((p[3] & 15) << 4) | (p[6] & 15),
                       ((p[4] & 15) << 4) | (p[7] & 15), wave))
    if len(offsets) == 2:
        p = bank[0][0]
        result.append(((p[2] << 1) | int(p[12] == 0)) & 255)
    return tuple(result)


@lru_cache(None)
def pitch(note, bend):
    # Driver quantization is 25 positions per semitone. Integer multiplication
    # and 106/100 steps reproduce the F-numbers, including the rounding.
    semitones, fraction = divmod(bend, 25)
    octave, degree = divmod(max(0, min(95, max(0, note - 12) + semitones)), 12)
    value = (0xcb78 * (10000 + 24 * fraction) // 250000) * 16384 * 9 // 0x1b503
    for _ in range(degree):
        value = value * 106 // 100
    return ((value + 4) >> 3) | (octave << 10)


def expected(mus, snd, cycles):
    period, events = score(mus)
    instruments = patches(snd)
    rhythm = bool(mus[58])
    pitch_range = 25 * min(12, max(mus[59], 1))
    program = [None] * 11
    velocity = [0] * 11
    volume = [127] * 11
    bend = [0] * 11
    active = [None] * 11
    result = []
    for cycle in range(cycles):
        for t, ch, op, arg in events:
            tick = cycle * period + t
            if op == 12:
                program[ch] = instruments[arg[0]]
            elif op == 10:
                volume[ch] = arg[0]
                if active[ch] is not None:
                    params = patch_values(program[ch], ch, rhythm, volume[ch])
                    result.append((tick, ch, "level", params[6 if len(params) == 11 else 1]))
            elif op == 14:
                value = arg[0] + arg[1] * 128 - 8192
                bend[ch] = int(value * pitch_range / 8192)
                if active[ch] is not None and (not rhythm or ch < 6):
                    result.append((tick, ch, "bend", pitch(active[ch], bend[ch])))
            elif op == 8 or arg[1] == 0:
                check(active[ch] is not None, f"unmatched source release at IRQ {tick}, channel {ch}")
                active[ch] = None
                result.append((tick, ch, "off"))
            else:
                check(active[ch] is None, f"overlap at IRQ {tick}, channel {ch}")
                active[ch] = arg[0]
                if arg[1] != velocity[ch]:
                    volume[ch] = velocity[ch] = arg[1]
                keyed = not rhythm or ch <= 6 or ch == 8
                fnum = pitch(arg[0], bend[ch] if ch != 8 or not rhythm else 0) if keyed else None
                check(program[ch] is not None, f"missing instrument for channel {ch}")
                params = patch_values(program[ch], ch, rhythm, volume[ch])
                result.append((tick, ch, "on", fnum, params))
        check(all(n is None for n in active), "sustained notes at MUS end")
    return period, result


def source_id(data, name, raw):
    gd3 = dword(data, 20)
    if not gd3 and raw:
        return Path(name).stem.upper()
    pos = gd3 + 20
    check(gd3 and data[pos:pos + 4] == b"Gd3 ", "GD3 missing")
    size = dword(data, pos + 8)
    check(pos + 12 + size == len(data), "GD3 size mismatch")
    fields = data[pos + 12:].decode("utf-16-le").split("\0")
    check(len(fields) == 12 and not fields[-1], "invalid GD3 fields")
    match = re.match(r"^([A-Z0-9]+)\.MUS and \1\.SND\.", fields[10], re.I)
    check(match, "missing MUS and SND source names in GD3 notes")
    return match.group(1).upper()


def read_vgm(data):
    check(data[:4] == b"Vgm " and dword(data, 4) == len(data) - 4,
          "bad VGM signature or size")
    check(dword(data, 0x50) == 3579545, "expected one YM3812 at 3579545 Hz")
    pos = (52 + dword(data, 52)) if dword(data, 52) else 64
    target = dword(data, 28)
    loop = dword(data, 32)
    writes = []
    loop_index = loop_frame = None
    frame = 0
    while pos < len(data):
        if target and pos == 28 + target:
            loop_index, loop_frame = len(writes), frame
        cmd = data[pos]
        pos += 1
        if cmd == 0x66:
            break
        if cmd == 0x5a:
            writes.append((frame, data[pos], data[pos + 1]))
            pos += 2
        elif cmd == 0x61:
            frame += word(data, pos)
            pos += 2
        elif cmd in (0x62, 0x63):
            frame += (735, 882)[cmd - 0x62]
        elif 0x70 <= cmd <= 0x7f:
            frame += cmd - 0x6f
        else:
            raise ValueError(f"unknown command {cmd:#x} at {pos - 1:#x}")
    else:
        raise ValueError("missing VGM end")
    check(frame == dword(data, 24), "VGM total mismatch")
    check((not target and not loop) or (target and loop > 0 and loop_frame == frame - loop),
          "VGM loop mismatch")
    check(pos == (20 + dword(data, 20) if dword(data, 20) else len(data)),
          "unexpected bytes after VGM end")
    return frame, loop, loop_index, writes


def actual(writes, rhythm, loop, loop_index, cycles, period):
    regs = bytearray(256)
    result = []
    max_skew = 0
    levels = {0x40 + slots(ch, rhythm)[-1]: ch for ch in range(11 if rhythm else 9)}

    def freq(ch):
        return regs[0xa0 + ch] | ((regs[0xb0 + ch] & 31) << 8)

    def attack(ch):
        offsets = slots(ch, rhythm)
        params = [regs[base + slot] for slot in offsets
                  for base in (0x20, 0x40, 0x60, 0x80, 0xe0)]
        if len(offsets) == 2:
            params.append(regs[0xc0 + ch])
        keyed = not rhythm or ch <= 6 or ch == 8
        return tick, ch, "on", freq(ch) if keyed else None, tuple(params)

    for turn in range(cycles + 1 if loop else 1):
        for frame, reg, value in writes[loop_index if turn else 0:]:
            frame += turn * loop
            tick = (frame * HZ + SCALE // 2) // SCALE
            if tick > period * cycles:
                break
            skew = abs(sample(tick) - frame)
            check(skew <= turn, f"timing mismatch at VGM sample {frame}")
            max_skew = max(max_skew, skew)
            prior = regs[reg]
            regs[reg] = value
            if tick == 0:
                check(not ((0xb0 <= reg <= 0xb8 and value & 32) or
                           (reg == 0xbd and value & 32 and value & 31)),
                      "unexpected key at startup")
                continue
            check(bool(regs[0xbd] & 32) == rhythm, f"rhythm mode at IRQ {tick}")
            if 0xb0 <= reg <= 0xb8:
                ch = reg - 0xb0
                if rhythm and ch >= 6:
                    check(not value & 32, f"melodic key during percussion at IRQ {tick}")
                    continue
                if (prior ^ value) & 32:
                    result.append(attack(ch) if value & 32 else (tick, ch, "off"))
                elif value & 32:
                    result.append((tick, ch, "bend", freq(ch)))
            elif reg == 0xbd:
                for i in range(5):
                    bit = 16 >> i
                    if (prior ^ value) & bit:
                        check(rhythm, f"drum write in melodic mode at IRQ {tick}")
                        result.append(attack(i + 6) if value & bit else (tick, i + 6, "off"))
            elif reg in levels:
                ch = levels[reg]
                active = (regs[0xbd] & (16 >> (ch - 6)) if rhythm and ch >= 6
                          else regs[0xb0 + ch] & 32)
                if active:
                    result.append((tick, ch, "level", value))
    return result, max_skew


def verify(k, mus, snd, data):
    total, loop, loop_index, writes = read_vgm(data)
    check(bool(loop) == (k not in SINGLE), "unexpected loop policy")
    cycles = 3 if loop else 1
    period, wanted = expected(mus, snd, cycles)
    end = sample(period)
    if loop:
        check(loop == end, f"expected {end} loop samples, got {loop}")
        check(0 <= total - loop < 2 * end, "unexpected loop start")
    else:
        # A slow OPL release can remain audible for many seconds after key-off.
        check(end <= total <= end + 30 * 44100, "unexpected single-play tail")
        check(writes and writes[-1][0] == end, "register writes outside the score")
    rhythm = bool(mus[58])
    got, skew = actual(writes, rhythm, loop, loop_index, cycles, period)
    for i, (left, right) in enumerate(zip(wanted, got)):
        check(left == right, f"event {i}, source {left}, VGM {right}")
    check(len(wanted) == len(got), f"expected {len(wanted)} events, got {len(got)}")
    counts = Counter(e[1] for e in wanted if e[0] <= period and e[2] == "on")
    drums = {n: counts[6 + i] if rhythm else 0 for i, n in enumerate(DRUMS)}
    return dict(id=k, ticks=period, score_samples=end, total_samples=total,
                tail_samples=0 if loop else total - end,
                loop_samples=loop, cycles=cycles, events_checked=len(got),
                max_wrap_error_samples=skew, channels=dict(counts), drums=drums,
                melodic=sum(counts.values()) - sum(drums.values()),
                percussion=sum(drums.values()),
                levels=sum(e[0] <= period and e[2] == "level" for e in wanted),
                bends=sum(
                    e[0] <= period and e[2] == "bend" for e in wanted))


def files(path):
    if path.is_dir():
        for p in sorted(path.iterdir()):
            if p.suffix.lower() in (".vgz", ".vgm"):
                yield p.name, p.read_bytes()
    elif path.suffix.lower() == ".zip":
        with zipfile.ZipFile(path) as archive:
            for info in archive.infolist():
                if info.filename.lower().endswith((".vgz", ".vgm")):
                    yield info.filename, archive.read(info)
    else:
        yield path.name, path.read_bytes()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game", type=Path)
    parser.add_argument("capture", type=Path)
    parser.add_argument("--raw", action="store_true", help="allow untagged source-named files")
    parser.add_argument("--partial", action="store_true", help="check a subset of the game score")
    parser.add_argument("--json", type=Path, help="write detailed audit results")
    args = parser.parse_args()
    inputs = {f.name.upper(): f for f in args.game.iterdir() if f.is_file()}
    keys = {name[:-4] for name in inputs if name.endswith(".MUS")}
    errors, checked, seen = [], [], set()
    for name, data in files(args.capture):
        try:
            if data.startswith(b"\x1f\x8b"):
                data = gzip.decompress(data)
            k = source_id(data, name, args.raw)
            check(k in keys and k not in seen, f"unknown or duplicate source {k}")
            seen.add(k)
            mus = inputs[k + ".MUS"].read_bytes()
            snd = inputs[k + ".SND"].read_bytes()
            checked.append(verify(k, mus, snd, data))
        except (ValueError, KeyError, IndexError, OSError, struct.error) as exc:
            errors.append(f"{name} - {exc}")
    if not args.partial:
        if len(keys) != 42:
            errors.append(f"expected 42 MUS files, found {len(keys)}")
        if seen != keys:
            errors.append("missing tracks " + ", ".join(sorted(keys - seen)))
    if not checked:
        errors.append("no captures passed verification")
    summary = {field: sum(item[field] for item in checked) for field in
               ("melodic", "percussion", "bends", "levels", "score_samples", "events_checked")}
    summary.update(passed=len(checked), errors=len(errors))
    if args.json:
        args.json.write_text(json.dumps(dict(summary=summary, errors=errors, tracks=checked),
                                        indent=2) + "\n", encoding="utf-8")
    for issue in errors:
        print(issue, file=sys.stderr)
    print(json.dumps(summary))
    return int(bool(errors))


if __name__ == "__main__":
    sys.exit(main())
