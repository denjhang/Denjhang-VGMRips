"""Decode the 35 instrument waves identified by the existing track-01 survey.

Reads the user's local Japanese revision-1 library and miniUSF only. It never
runs the sequencer. Input ROM and Project64 RAM are stored in swapped words.
"""
import hashlib
import struct
import subprocess
import sys


LIB_HASH = "d9589b99265a1e09040d93edfc17c2594225d2d60c191dbd3b3f590e3713387d"
MEMBERS = ("NUS-NOBJ-JPN.usflib", "01 Overture.miniusf")


def memory(archive):
    """Read the sparse ROM, byte coverage and RDRAM from the specified 7z file."""
    # Match lazyusf2 usf_upload_section and its Project64 save state layout.
    rom = bytearray(0x600000)
    coverage = bytearray(len(rom))
    save = bytearray(0x40275c)
    tar = "C:/Windows/System32/tar.exe" if sys.platform == "win32" else "bsdtar"
    for name in MEMBERS:
        blob = subprocess.check_output([tar, "-xOf", archive, name])
        if name == MEMBERS[0] and hashlib.sha256(blob).hexdigest() != LIB_HASH:
            raise ValueError("Expected NUS-NOBJ-JPN.usflib Rev 1")
        if len(blob) < 16 or blob[:4] != b"PSF!" or any(blob[8:12]):
            raise ValueError("Expected USF reserved section")
        length = struct.unpack_from("<I", blob, 4)[0]
        if 16 + length > len(blob):
            raise ValueError("Truncated USF section")
        data = memoryview(blob)[16:16 + length]
        pos = 0
        for buf in (rom, save):
            marker = data[pos:pos + 4]
            pos += 4
            if marker == bytes(4):
                continue
            if marker != b"SR64":
                raise ValueError("Bad USF section marker")
            while True:
                size = struct.unpack_from("<I", data, pos)[0]
                pos += 4
                if not size:
                    break
                start = struct.unpack_from("<I", data, pos)[0]
                pos += 4
                if start + size > len(buf) or pos + size > len(data):
                    raise ValueError("Invalid sparse section")
                buf[start:start + size] = data[pos:pos + size]
                if buf is rom:
                    coverage[start:start + size] = b"\x01" * size
                pos += size
        if pos != len(data):
            raise ValueError("Unexpected bytes after USF sections")
    if struct.unpack_from("<II", save) != (0x23d8a6c8, 0x400000):
        raise ValueError("Unexpected save-state layout")
    return rom, coverage, memoryview(save)[0x75c:0x40075c]


def words16(data, addr, count):
    return [struct.unpack_from("<h", data, (addr + 2 * i) ^ 2)[0] for i in range(count)]


def decode(data, table):
    """Two groups of eight signed 4-bit residuals per 9-byte VADPCM frame."""
    out = [0, 0]
    for pos in range(0, len(data), 9):
        code = data[pos]
        scale = min(12, code >> 4)
        base = (code & 15) * 16
        a, b = table[base:base + 8], table[base + 8:base + 16]
        if len(b) != 8:
            raise ValueError("Invalid ADPCM predictor index")
        for off in (pos + 1, pos + 5):
            prev2, prev1 = out[-2:]
            r = [(((x >> bit & 15) ^ 8) - 8) << scale
                 for x in data[off:off + 4] for bit in (4, 0)]
            for i in range(8):
                acc = (r[i] << 11) + a[i] * prev2 + b[i] * prev1
                for k in range(i):
                    acc += b[k] * r[i - k - 1]
                # The HLE decoder uses a signed 32-bit accumulator.
                acc = ((acc + 0x80000000) & 0xffffffff) - 0x80000000
                out.append(max(-32768, min(32767, acc >> 11)))
    return out[2:]


def instrument(rom, coverage, ram, book):
    """Return metadata and mono PCM16LE. Loop indices are in samples, end exclusive."""
    if not 32 <= book < len(ram) or book % 4:
        raise ValueError("Invalid instrument book address")
    base, n, flags, loop, bookptr, _, order, predictors = struct.unpack_from("<8I", ram, book - 32)
    if (bookptr & 0xffffff) + 8 != book or flags != 0x10000 or order != 2 or n % 9:
        raise ValueError(f"Unexpected wave descriptor at {book - 32:#x}")
    if not 1 <= predictors <= 16 or book + 32 * predictors > len(ram):
        raise ValueError("Invalid ADPCM codebook size")
    if not n or base + n > len(rom) or base % 4:
        raise ValueError("Invalid ROM extent")
    codebook = words16(ram, book, order * predictors * 8)
    frames = bytes(rom[i ^ 3] for i in range(base, base + n))
    missing = sum(1 - coverage[i ^ 3] for i in range(base, base + n))
    samples = decode(frames, codebook)
    start = end = count = loop_frame = state_ok = None
    if loop:
        loop &= 0xffffff
        if loop % 4 or loop + 44 > len(ram):
            raise ValueError("Invalid loop address")
        start, end, count = struct.unpack_from("<3I", ram, loop)
        if not 0 <= start < end <= len(samples):
            raise ValueError(f"Invalid loop for {book:#x}")
        history = words16(ram, loop + 12, 16)
        loop_frame = start & ~15
        state_ok = history == samples[loop_frame:loop_frame + 16]
    pcm = struct.pack(f"<{len(samples)}h", *samples)
    info = dict(book=book, base=base, adpcm_bytes=n, samples=len(samples),
                loop_start=start, loop_end=end, loop_count=count,
                file=f"{book:06x}.pcm", loop_address=loop or None,
                order=order, predictors=predictors, missing_bytes=missing,
                loop_frame=loop_frame, loop_state_ok=state_ok,
                pcm_sha256=hashlib.sha256(pcm).hexdigest())
    return info, pcm
