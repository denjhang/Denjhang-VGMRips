"""Regression checks for the two MD captures repaired in 1.02 and 1.03.

Read the original YM2612 commands independently of the package catalog.
Use --tf-rom to compare both passes with the local cartridge voice bank.
"""

import argparse
import gzip
import hashlib
import struct
import zipfile
from collections import Counter
from pathlib import Path


TF = "Thunder Force II Deluxe"
SH = "Shinobi MD"
# Physical operator order in the register file is 1, 3, 2, 4.
CARRIERS = ((3,),) * 4 + ((2, 3), (1, 2, 3), (1, 2, 3), (0, 1, 2, 3))
LONG_CUES = {1, 3, 6, 7, 8, 9, 10}


# These 13 logo parameters survive the music menu but are reset on level entry.
# The XGM logo itself uses a separate driver and should keep its original voice.
STAGE_RESET = (0x34, 0x75, 0x76, 0x7D, 0x7E, 0x135, 0x170, 0x171,
               0x174, 0x175, 0x178, 0x17C, 0x17D)
TF_ROM = "b1519a34faab3f0f49bda7a0868c14eb2c540eaf411312177438032c8eaf8532"


def voices(path):
    """Read the static parameters in the driver's logical operator order."""
    rom = path.read_bytes()
    if hashlib.sha256(rom).hexdigest() != TF_ROM:
        raise ValueError("Expected the local Golden Master Revision 38 cartridge")
    bank = set()
    for i in range(42):
        offset = 0xD190 + i * 36
        voice = rom[offset:offset + 36]
        # Skip TL (dynamic level), pitch, pan and software effects.
        bank.add(bytes([voice[0] & 63]) + voice[2:6] + voice[10:26])
    return bank


def starts(data, repeat=False, initial=None):
    """Yield tick, channel, carrier attack rate and voice at each key-on."""
    def u32(pos):
        return struct.unpack_from("<I", data, pos)[0]

    p = 52 + u32(52)
    loop = 28 + u32(28) if repeat and u32(28) else None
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
            if initial is not None and tick == 0:
                initial[addr] = value
            if addr != 0x28 or value < 16:
                continue
            if value & 0xF0 != 0xF0 or value & 3 == 3:
                raise ValueError("Expected a four-operator key-on")
            channel = (value & 3) + (4 if value & 4 else 1)
            bank = (value & 3) + (256 if value & 4 else 0)
            slots = CARRIERS[regs[bank + 0xB0] & 7]
            rate = max(regs[bank + 0x50 + 4 * s] & 31 for s in slots)
            voice = bytes([regs[bank + 0xB0] & 63]) + bytes(
                regs[bank + row + op]
                for row in (0x30, 0x50, 0x60, 0x70, 0x80)
                for op in (0, 8, 4, 12)
            )
            yield tick, channel, rate, voice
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
            if loop is not None:
                if tick != u32(24) or not 52 + u32(52) <= loop < p - 1:
                    raise ValueError("Invalid loop")
                p, loop = loop, None
                continue
            if tick != u32(24) + (u32(32) if repeat else 0):
                raise ValueError("Incorrect sample count")
            return
        else:
            raise ValueError(f"Unexpected command 0x{cmd:02X}")
    raise ValueError("Missing end of stream")


def note_starts(data):
    """Yield first-pass tick, channel and highest carrier attack rate."""
    for t, ch, rate, _ in starts(data):
        yield t, ch, rate


def check(path, bank=None):
    with zipfile.ZipFile(path) as pack:
        game, = (n[:-4] for n in pack.namelist() if n.endswith(".m3u"))
        titles = pack.read(game + ".m3u").decode("ascii").splitlines()
        if len(titles) != {TF: 22, SH: 10}.get(game):
            raise ValueError(f"Unexpected playlist for {path}")
        errors = 0
        total = compared = mismatches = 0
        for number, name in enumerate(titles, 1):
            data = gzip.decompress(pack.read(name))
            initial = {}
            music = game == TF and number != 1
            check_bank = music and bank is not None
            end = struct.unpack_from("<I", data, 24)[0]
            notes = []
            bad = Counter()
            for t, ch, rate, voice in starts(data, check_bank, initial):
                if t < end:
                    notes.append((t, ch, rate))
                if check_bank:
                    compared += 1
                    if voice not in bank:
                        bad[ch] += 1
            if bad:
                print(name, "unmatched voices by channel", dict(sorted(bad.items())))
                mismatches += sum(bad.values())
            if music:
                stale = {hex(r): initial.get(r) for r in STAGE_RESET if initial.get(r) != 0}
                if stale:
                    print(name, "incorrect stage initialization", stale)
                    errors += len(stale)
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
        if compared:
            print(game, f"{compared} voice checks including repeats, {mismatches} mismatches")
            errors += mismatches
        print(game, f"{total} key-ons, {errors} regressions")
        return errors


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archives", nargs="+", type=Path)
    parser.add_argument("--tf-rom", type=Path, help="local Thunder Force II Deluxe Rev. 38 BIN")
    args = parser.parse_args()
    bank = voices(args.tf_rom) if args.tf_rom else None
    raise SystemExit(int(sum(check(f, bank) for f in args.archives) > 0))
