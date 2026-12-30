"""Check the B3CJ 1.01 listening route against a local CHT 1.1 cartridge.

The route is a manual reading of the game, not a sort of script addresses.
See docs/b3cj.md for the choices, overwrites and alternate first appearances.
"""

import argparse
import json
import struct
from pathlib import Path

import gba_se


# (PSI3 number, byte offset in the unpacked script). None denotes a Thumb
# call to the BGM routine, in which case the offset is relative to the ROM.
ROUTE = (
    # Title, character selection, introduction, tutorial and village.
    (None, 0x641A4), (None, 0x60BB2), (1602, 0x76), (32, 0x10C),
    (None, 0x28160), (1603, 0x12), (1603, 0x650), (1603, 0x20D4),
    (1603, 0x243A), (1605, 0x44),
    # Forge, chase, first mine fight, meeting and opening credits.
    (None, 0x6E4DC), (1609, 0x166), (1611, 0x6C), (1612, 0xA4),
    (33, 0x160), (1613, 0x1BF6), (1616, 0x39A), (1617, 0x8C6),
    (36, 0x16C), (None, 0x663FA),
    # Day 2, visiting the elder before returning the hammer.
    (311, 0x2AC), (3001, 0x818), (3004, 0x8E4), (1720, 0x5C8), (1730, 0x12),
    # Days 3, 4, 5, 7, 8 and 10.
    (1803, 0x2B08), (3061, 0xA0E), (521, 0x602), (1922, 0x1696),
    (631, 0x7DE), (3241, 0x6F2), (3271, 0x71E), (3331, 0x376),
    # Final day.
    (3361, 0x7A2), (2714, 0x4554), (2807, 0x1812), (2817, 0x3842),
    (2819, 0xC88), (None, 0xAAAEC),
)
EXTRAS = ((None, 0x7949A), (None, 0x28118), (None, 0xB3542))


def script(rom, number):
    """Expand one GBA LZ77 block from the verified cartridge's script bank."""
    table = 0x1718FFC
    # The Chinese patch relocated blocks. The old lengths for e.g. 311
    # and 521 are too short. Bound each read by the next block instead.
    block, following = struct.unpack_from("<I4xI", rom, table + 8 + number * 8)
    data = memoryview(rom)[table + 16 * block:table + 16 * following]
    if not data or data[0] != 0x10:
        raise ValueError(f"Missing script {number}")
    size = int.from_bytes(data[1:4], "little")
    out = bytearray()
    pos = 4
    while len(out) < size:
        flags = data[pos]
        pos += 1
        for bit in reversed(range(8)):
            if len(out) >= size:
                break
            if flags & (1 << bit):
                a, b = data[pos:pos + 2]
                pos += 2
                distance = (a % 16) * 256 + b + 1
                for _ in range((a >> 4) + 3):
                    out.append(out[-distance])
            else:
                out.append(data[pos])
                pos += 1
    if out[:4] != b"PSI3" or len(out) != size or struct.unpack_from("<I", out, 4)[0] != size:
        raise ValueError(f"Bad PSI3 header or length for script {number}")
    return out


def song_at(rom, number, offset):
    if number is None:
        # movs r0, #id followed by BL, with one extra move for the lottery.
        pos = offset - (4 if offset == 0xB3542 else 2)
        mov, = struct.unpack_from("<H", rom, pos)
        hi, lo = struct.unpack_from("<HH", rom, offset)
        delta = 0x14544 - (offset + 4)
        target = (0xF000 | ((delta >> 12) & 0x7FF), 0xF800 | ((delta >> 1) & 0x7FF))
        if mov >> 8 != 0x20 or (hi, lo) != target:
            raise ValueError(f"Unexpected BGM call at {offset:#x}")
        return mov & 255
    data = script(rom, number)
    op, literal, song, end, *volume = struct.unpack_from("<7H", data, offset)
    if op not in (0x331, 0x46E) or (literal, end) != (1, 0) or volume != [1, 256, 0]:
        raise ValueError(f"Expected full-volume BGM at {number}+{offset:#x}")
    return song


def check(path):
    image, rom = gba_se.read_image(path)
    if image.driver.code != "B3CJ":
        raise ValueError("Expected B3CJ CHT 1.1")
    catalog = json.loads(Path(__file__).with_name("catalog.json").read_text("utf8"))
    tracks = catalog["gba-b3cj"]["tracks"]
    actual = [song_at(rom, *location) for location in ROUTE + EXTRAS]
    actual.extend([*range(901, 932), *range(951, 985), 115, 123, 267, 291])
    if actual != [track["id"] for track in tracks]:
        raise ValueError("B3CJ route and catalog disagree")
    # Alternate calls, including the chase override and the hammer decision.
    for number, offset, expected in (
        (211, 0x222, 28), (1613, 0x24FA, 41), (1613, 0x34A8, 40),
        (1711, 0x1506, 33), (1810, 0xD64, 19), (89, 0x162, 7), (90, 0x160, 8),
    ):
        if song_at(rom, number, offset) != expected:
            raise ValueError(f"Unexpected cue at {number}+{offset:#x}")
    for number, offset, mode in ((1611, 0x6C, 1), (3001, 0x818, 0), (1711, 0x2326, 2)):
        data = script(rom, number)
        if struct.unpack_from("<H12x3H", data, offset) != (0x46E, 1, mode, 0):
            raise ValueError(f"Unexpected map override at {number}+{offset:#x}")
    # Choice targets are relative to the end of the 16-byte PSI3 header.
    plaza = script(rom, 1711)
    for offset, opcode, target in ((0xE36, 0x30D, 0xE7A), (0xE56, 0x30D, 0x1454),
                                    (0x1450, 3, 0x1C30)):
        if struct.unpack_from("<HH", plaza, offset) != (opcode, target - 16):
            raise ValueError("Unexpected hammer branch")
    return actual


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cartridge", type=Path)
    ids = check(parser.parse_args().cartridge)
    print("Story:", *ids[:len(ROUTE)])
    print("Extras:", *ids[len(ROUTE):len(ROUTE) + len(EXTRAS)])
