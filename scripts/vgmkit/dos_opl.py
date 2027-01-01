#!/usr/bin/env python3
"""Audit single-YM3812 VGM/VGZ tracks inside ZIPs. No extraction or playback.

Usage: python dos_opl.py [--json] pack.zip [another.zip ...]
The sample timeline is 44,100 Hz. Hashes cover the ZIP and uncompressed VGM.
Counts describe one traversal of the stored commands, without looping.
"""
import argparse
import gzip
import hashlib
import json
import struct
import sys
import zipfile
import zlib


LIMIT = 32 * 1024 * 1024


def require(ok, why):
    if not ok:
        raise ValueError(why)


def inspect_vgm(data, clock=3579545):
    def word(pos):
        return struct.unpack_from("<I", data, pos)[0]

    require(len(data) >= 0x54 and data[:4] == b"Vgm ", "invalid VGM header")
    require(word(4) + 4 == len(data), "incorrect EOF offset")
    require(0x151 <= word(8) <= 0x171, "expected VGM 1.51 through 1.71")
    require(word(0x50) == clock, "unexpected YM3812 clock or chip flags")
    pos = 0x34 + word(0x34)
    end = 0x14 + word(0x14) if word(0x14) else len(data)
    require(0x54 <= pos < end <= len(data), "invalid data or tag offset")
    if end != len(data):
        require(end + 12 <= len(data) and data[end:end+4] == b"Gd3 "
                and end + 12 + word(end + 8) == len(data), "invalid GD3 extent")
    loop = 0x1c + word(0x1c) if word(0x1c) else None
    loop_start = None
    samples = writes = melodic = percussion = 0
    regs = bytearray(256)
    while pos < end:
        if pos == loop:
            loop_start = samples
        op = data[pos]
        pos += 1
        if op == 0x66:
            break
        if op in (0x5a, 0x61):
            require(pos + 2 <= end, "truncated command at 0x%x" % (pos - 1))
            a, b = data[pos], data[pos + 1]
            pos += 2
            if op == 0x61:
                samples += a + 256 * b
                continue
            writes += 1
            # Count rising key bits, excluding melodic channels used as drums.
            if 0xb0 <= a <= 0xb8 and (a < 0xb6 or not regs[0xbd] & 0x20):
                if b & ~regs[a] & 0x20:
                    melodic += 1
            elif a == 0xbd and b & 0x20:
                old = regs[a] if regs[a] & 0x20 else 0
                percussion += bin(b & ~old & 31).count("1")
            regs[a] = b
        elif 0x70 <= op <= 0x7f:
            samples += op - 0x6f
        elif op in (0x62, 0x63):
            samples += 735 if op == 0x62 else 882
        else:
            raise ValueError("unsupported command 0x%02x at 0x%x" % (op, pos - 1))
    else:
        raise ValueError("missing end command")
    require(pos == end, "unexpected bytes after end command")
    require(writes > 0, "no YM3812 writes")
    require(samples > 0 and samples == word(0x18), "total samples mismatch")
    if loop is None:
        require(word(0x20) == 0, "loop length without loop offset")
    else:
        require(loop_start is not None, "loop offset is not a command boundary")
        require(samples - loop_start == word(0x20) > 0, "invalid loop length")
    return dict(clock_hz=word(0x50), samples=samples, loop_offset=loop,
                loop_start=loop_start, loop_samples=word(0x20), writes=writes,
                melodic_key_ons=melodic, drum_triggers=percussion,
                vgm_sha256=hashlib.sha256(data).hexdigest())


def inspect_zip(path, clock):
    digest = hashlib.sha256()
    tracks = []
    with open(path, "rb") as source:
        for chunk in iter(lambda: source.read(1048576), b""):
            digest.update(chunk)
        with zipfile.ZipFile(source) as archive:
            seen = set()
            for member in archive.infolist():
                name = member.filename.casefold()
                if not name.endswith((".vgz", ".vgm")):
                    continue
                require(name not in seen, "duplicate track: " + member.filename)
                seen.add(name)
                try:
                    require(member.file_size <= LIMIT + 65536, "oversize member")
                    with archive.open(member) as stream:
                        if name.endswith(".vgz"):
                            with gzip.GzipFile(fileobj=stream) as gz:
                                data = gz.read(LIMIT + 1)
                        else:
                            data = stream.read(LIMIT + 1)
                    require(len(data) <= LIMIT, "VGM exceeds 32 MiB")
                    tracks.append(dict(name=member.filename, **inspect_vgm(data, clock)))
                except (ValueError, OSError, EOFError, zlib.error, zipfile.BadZipFile) as exc:
                    raise ValueError("%s: %s" % (member.filename, exc)) from exc
    require(tracks, "no VGM or VGZ tracks")
    totals = {k: sum(t[k] for t in tracks)
              for k in ("samples", "writes", "melodic_key_ons", "drum_triggers")}
    totals.update(tracks=len(tracks), loops=sum(t["loop_samples"] > 0 for t in tracks))
    return dict(path=path, zip_sha256=digest.hexdigest(), totals=totals, tracks=tracks)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("zips", nargs="+")
    parser.add_argument("--json", action="store_true", help="print a JSON array")
    parser.add_argument("--clock", type=int, default=3579545, help="expected YM3812 Hz")
    args = parser.parse_args()
    if not 0 < args.clock < 1 << 30:
        parser.error("--clock must be a positive frequency below 2^30")
    results = []
    failed = False
    for path in args.zips:
        try:
            result = inspect_zip(path, args.clock)
        except (OSError, ValueError, RuntimeError, EOFError, zipfile.BadZipFile) as exc:
            failed = True
            result = dict(path=path, error=str(exc))
            print("%s: %s" % (path, exc), file=sys.stderr)
        results.append(result)
        if not args.json and "tracks" in result:
            print(path, result["zip_sha256"])
            print("Hz samples loop_samples writes melodic_key_ons drum_triggers VGM_SHA256 track")
            for row in result["tracks"]:
                print("{clock_hz} {samples} {loop_samples} {writes} {melodic_key_ons} "
                      "{drum_triggers} {vgm_sha256} {name}".format(**row))
            print("Total", result["totals"])
    if args.json:
        print(json.dumps(results, indent=2))
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
