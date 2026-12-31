"""Standard SCSP PCM bank transfers and exact-timing wait codes."""
import struct
import zlib

import numpy as np

from ymz280 import _wait


def wait(buf, n):
    if n < 0:
        raise ValueError("Backwards timestamp")
    # Two short waits beat a 16-bit wait for these lengths.
    if 17 <= n <= 32:
        buf.extend((0x7f, 0x6f+n-16))
    elif 736 <= n <= 751 or 883 <= n <= 898:
        base = 735 if n < 882 else 882
        buf.extend((0x62 if base == 735 else 0x63, 0x6f+n-base))
    elif n in (1470, 1617, 1764):
        buf.extend((0x63 if n == 1764 else 0x62, 0x62 if n == 1470 else 0x63))
    else:
        _wait(buf, n)


def block(kind, data):
    return struct.pack("<BBBI", 0x67, 0x66, kind, len(data))+data


def delta(data):
    a = np.frombuffer(data, dtype=np.uint8)
    return np.diff(a, prepend=np.uint8(0)).tobytes()


def bank_transfer(image, patches, delay):
    """Use the SCSP bank (06/46) and a single 68 transfer including the delay ring."""
    if not 0 < len(image)+delay <= 524288 or delay % 8:
        raise ValueError("Invalid SCSP RAM layout")
    starts = sorted(p.start-delay for p in patches.values())
    if starts[0] != 0:
        raise ValueError("Unexpected gap at start of bank")
    groups = []
    for a, b in zip(starts, starts[1:]+[len(image)]):
        raw = image[a:b]
        dpcm = len(zlib.compress(delta(raw), 6))+20 < len(zlib.compress(raw, 6))
        if groups and groups[-1][0] == dpcm:
            groups[-1][1].extend(raw)
        else:
            groups.append((dpcm, bytearray(raw)))
    # Some cores leave RAM uninitialised, even on reset.
    buf = bytearray(block(0x46, struct.pack("<BIBBBH", 0, delay, 8, 1, 0, 0)+bytes(delay//8)))
    if any(encoded for encoded, _ in groups):
        buf += block(0x7f, struct.pack("<BBBBH", 1, 0, 8, 8, 256)+bytes(range(256)))
    for encoded, data in groups:
        if encoded:
            buf += block(0x46, struct.pack("<BIBBBH", 1, len(data), 8, 8, 0, 0)+delta(data))
        else:
            buf += block(6, data)
    buf += b"\x68\x66\x06"+bytes(6)+(len(image)+delay).to_bytes(3, "little")
    return buf
