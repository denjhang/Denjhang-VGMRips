"""Decode the independent B3CJ voice archive played through MP2K song 999."""

import hashlib
import struct
import sys
from array import array


# The stream pump initializes two 7884-sample WaveData buffers in EWRAM.
# Each rate field is 0x00F66000 in units of 1/1024 Hz.
SAMPLE_RATE = 15_768
_START = 0x1E2261C
_END = 0x1FBB1FC
_SHA256 = "a89f723b729a882b9ad2bf2fee179836985d159d9c09f976b6141f668261ad34"
_STEP = (57, 57, 57, 57, 77, 102, 128, 153)
_SHORT = {21, 24, 59, 73}


def _decode(payload, samples):
    """Follow the Thumb decoder at 0x080134FC up to its final PCM8 shift."""
    if not 0 < samples <= len(payload) * 2:
        raise ValueError("Invalid ADPCM sample count")
    output = array("h")
    predictor, step = 0, 127
    for i in range(samples):
        byte = payload[i >> 1]
        nibble = byte & 15 if i & 1 else byte >> 4
        magnitude = nibble & 7
        delta = ((2 * magnitude + 1) * step) >> 3
        predictor += -delta if nibble & 8 else delta
        step = min(24576, max(127, step * _STEP[magnitude] >> 6))
        # Clamping is only applied to the output, never to the accumulator.
        output.append(min(32767, max(-32768, predictor)))
    if sys.byteorder != "little":
        output.byteswap()
    return output.tobytes()


def _entries(data):
    """Walk the archive directory. Offsets and extents use 16-byte units."""
    if len(data) < 8:
        raise ValueError("Truncated B3CJ archive")
    count, version, group = struct.unpack_from("<HHI", data)
    if not count or (version, group) != (1, 4) or len(data) < 8 + count * 8:
        raise ValueError("Invalid B3CJ archive header")
    end = (8 + count * 8 + 15) & ~15
    for idx in range(count):
        block, size = struct.unpack_from("<II", data, 8 + idx * 8)
        pos = block * 16
        if pos != end or pos + size * 16 > len(data):
            raise ValueError(f"Invalid extent for voice {idx}")
        if not size:
            continue
        end = pos + size * 16
        samples, = struct.unpack_from("<I", data, pos)
        capacity = 2 * (end - pos - 4)
        # Four odd counts exceed the allocated space by a nibble. Never
        # consume the following clip's length field to invent that sample.
        if idx in _SHORT and samples == capacity + 1:
            samples = capacity
        if samples <= 0 or not 0 <= capacity - samples < 32:
            raise ValueError(f"Invalid sample count for voice {idx}")
        yield 2000 + idx, data[pos + 4:end], samples
    if end != len(data):
        raise ValueError("Unexpected trailing data in B3CJ archive")


def decode_voices(rom: bytes) -> dict[int, bytes]:
    """Return mono signed PCM16LE by external voice ID, skipping empty slots."""
    data = memoryview(rom)[_START:_END]
    if len(data) != _END - _START or hashlib.sha256(data).hexdigest() != _SHA256:
        raise ValueError("Unsupported or damaged B3CJ voice archive")
    return {key: _decode(payload, n) for key, payload, n in _entries(data)}
