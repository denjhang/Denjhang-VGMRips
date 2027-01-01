"""Regression checks for the two MD captures repaired in version 1.02.

Read the original YM2612 commands independently of the package catalog.
This checks for two known recording errors. It does not emulate the chip.
"""

import argparse
import gzip
import struct
import zipfile
from collections import Counter
from pathlib import Path


TF = "Thunder Force II Deluxe"
SH = "Shinobi MD"
# Physical operator order in the register file is 1, 3, 2, 4.
CARRIERS = ((3,),) * 4 + ((2, 3), (1, 2, 3), (1, 2, 3), (0, 1, 2, 3))
LONG_CUES = {1, 3, 6, 7, 8, 9, 10}


def note_starts(data):
    """Yield first-pass tick, channel and highest carrier attack rate."""
    def u32(pos):
        return struct.unpack_from("<I", data, pos)[0]

    p = 52 + u32(52)
    tick = 0
    regs = bytearray(512)
    while p < len(data):
        cmd = data[p]
        p += 1
        if cmd in (0x52, 0x53):
            addr = (cmd - 0x52) * 256 + data[p]
            value = data[p + 1]
            regs[addr] = value
            p += 2
            if addr != 0x28 or value < 16:
                continue
            if value & 0xF0 != 0xF0 or value & 3 == 3:
                raise ValueError("Expected a four-operator key-on")
            channel = (value & 3) + (4 if value & 4 else 1)
            bank = (value & 3) + (256 if value & 4 else 0)
            slots = CARRIERS[regs[bank + 0xB0] & 7]
            rate = max(regs[bank + 0x50 + 4 * s] & 31 for s in slots)
            yield tick, channel, rate
        elif cmd == 0x50:
            p += 1
        elif cmd == 0x61:
            tick += struct.unpack_from("<H", data, p)[0]
            p += 2
        elif cmd in (0x62, 0x63):
            tick += 735 if cmd == 0x62 else 882
        elif 0x70 <= cmd <= 0x7F:
            tick += cmd - 0x6F
        elif 0x80 <= cmd <= 0x8F:
            tick += cmd & 15
        elif cmd == 0x67:
            p += 6 + u32(p + 2)
        elif cmd == 0xE0:
            p += 4
        elif cmd == 0x66:
            if tick != u32(24):
                raise ValueError("Incorrect sample count")
            return
        else:
            raise ValueError(f"Unexpected command 0x{cmd:02X}")
    raise ValueError("Missing end of stream")


def check(path):
    with zipfile.ZipFile(path) as pack:
        game, = (n[:-4] for n in pack.namelist() if n.endswith(".m3u"))
        titles = pack.read(game + ".m3u").decode("ascii").splitlines()
        if len(titles) != {TF: 22, SH: 10}.get(game):
            raise ValueError(f"Unexpected playlist for {path}")
        errors = 0
        total = 0
        for number, name in enumerate(titles, 1):
            notes = list(note_starts(gzip.decompress(pack.read(name))))
            if not name.startswith(f"{number:02d} ") or not notes:
                raise ValueError(f"Missing or misplaced cue {name}")
            total += len(notes)
            muted = Counter(ch for _, ch, ar in notes if not ar)
            if muted:
                print(name, "zero carrier attack rate", dict(sorted(muted.items())))
                errors += sum(muted.values())
            # All seven long cues have new notes during the attract-mode stall.
            if game == SH and number in LONG_CUES:
                if not any(2284 * 441 < t < 2327 * 441 for t, _, _ in notes):
                    print(name, "no key-on between 22.84 and 23.27 seconds")
                    errors += 1
        print(game, f"{total} key-ons, {errors} regressions")
        return errors


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archives", nargs="+", type=Path)
    raise SystemExit(int(sum(check(f) for f in parser.parse_args().archives) > 0))
