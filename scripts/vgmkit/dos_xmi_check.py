"""Compare locally supplied GAME##.XMI attacks with the dual OPL3 edition."""
import argparse
from collections import Counter
import gzip
from io import BytesIO
import json
from pathlib import Path
import re
import struct
import zipfile


def require(ok, message):
    if not ok:
        raise ValueError(message)


def xmi(data):
    def var():
        n = 0
        for _ in range(5):
            v = stream.read(1)[0]
            n = n * 128 + (v & 127)
            if v < 128:
                return n
        raise ValueError("bad XMIDI length")

    base = data.index(b"EVNT") + 8
    size = int.from_bytes(data[base-4:base], "big")
    stream = BytesIO(data[base:base+size])
    starts = Counter()
    tick = bends = 0
    while True:
        v = stream.read(1)[0]
        if v < 128:
            tick += v
        elif v == 255:
            kind = stream.read(1)[0]
            stream.read(var())
            if kind == 47:
                break
        elif v >> 4 == 9:
            key, velocity = stream.read(2)
            require(key < 128 and 0 < velocity < 128, "unexpected note")
            starts[(tick*735+1)//2] += 1
            var()
        elif v >> 4 in (11, 12, 13, 14):
            stream.read(1 if v >> 4 in (12, 13) else 2)
            bends += int(v >> 4 == 14)
        else:
            raise ValueError("unexpected XMIDI event")
    return starts, bends, tick


def opl(data):
    word = lambda p: struct.unpack_from("<I", data, p)[0]
    require(data[:4] == b"Vgm " and word(4)+4 == len(data), "bad VGM length")
    require(word(0x5c) == 14318180 | 0x40000000, "expected two YMF262 chips")
    pos = 0x34 + word(0x34)
    total = word(24)
    t = bends = 0
    regs = bytearray(1024)
    starts = Counter()
    held = {}
    pitch = {}
    while True:
        op = data[pos]
        pos += 1
        if op == 0x66:
            break
        if op == 0x61:
            t += int.from_bytes(data[pos:pos+2], "little")
            pos += 2
            continue
        port = (0x5e, 0x5f, 0xae, 0xaf).index(op)
        reg, value = data[pos:pos+2]
        pos += 2
        k = port * 256 + reg
        if 0xb0 <= reg <= 0xb8:
            if value & 32:
                require(reg not in (0xb3, 0xb4, 0xb5), "key on secondary operator")
                require(regs[(port//2)*512 + 0x104] == 63, "incorrect pair mask")
                note = value % 32 * 256 + regs[k-16]
                if k not in held:
                    starts[t] += 1
                    held[k] = t
                elif pitch[k] != note:
                    bends += 1
                pitch[k] = note
            elif k in held:
                require(held.pop(k) < t, "zero-length attack")
        regs[k] = value
    require(pos == word(20)+20 and t == total and not held, "bad end state")
    return starts, bends, total


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("zip", type=Path)
    parser.add_argument("game", type=Path, help="directory containing GAME01.XMI to GAME24.XMI")
    args = parser.parse_args()
    rows = {}
    with zipfile.ZipFile(args.zip) as z:
        for name in z.namelist():
            if not name.endswith(".vgz") or name.startswith("01 "):
                continue
            with gzip.GzipFile(fileobj=BytesIO(z.read(name))) as f:
                raw = f.read(32 * 1024 * 1024 + 1)
            require(len(raw) <= 32 * 1024 * 1024, "oversized VGM")
            gd = struct.unpack_from("<I", raw, 20)[0] + 32
            song = re.match(r"GAME(?:0[1-9]|1\d|2[0-4])\.XMI", raw[gd:].decode("utf-16le").split("\0")[10])
            require(song and song[0] not in rows, "missing or duplicate source")
            key = song[0]
            src, events, last = xmi((args.game / key).read_bytes())
            dst, changes, total = opl(raw)
            require(src == dst, "attack timing differs in " + name)
            require(bool(events) == bool(changes), "missing pitch motion in " + name)
            tail = 44100 if key in ("GAME18.XMI", "GAME19.XMI") else 0
            require(total == ((last+1)*735+1)//2 + tail, "duration differs in " + name)
            rows[key] = dict(file=name, attacks=sum(src.values()), pitch_events=events,
                             frequency_changes=changes)
    require(len(rows) == 24, "expected 24 FM tracks")
    print(json.dumps(rows, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
