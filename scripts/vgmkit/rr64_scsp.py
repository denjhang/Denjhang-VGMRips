"""Convert the local Ridge Racer 64 miniUSFs to native-rate SCSP streams.

The game has one looping VADPCM voice, with a small channel-level difference.
Store its two byte planes once and an exact, bit-packed stereo correction.
Short, independently triggered SCSP pages reuse the original loop in RAM.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
import gzip
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import tempfile
import wave

import numpy as np

from ymz280 import _wait
from scsp_pack import delta
from ob64_mini import pack

ROOT = Path(__file__).resolve().parents[2]
PROBE = ROOT / ".tools/ob64-probe"
WORK = PROBE / "ridge-investigate"
RATE = 22047
PAGE = 512
STRIDE = 32768
# Keep the original 16-bit signal in the SCSP planes. The volume modifier
# leaves 9 dB more headroom than the original +12 dB playback setting.
VOLUME = 16
OUTPUT_RATES = (24000, 32000, 37800, 44100, 48000, 88200, 96000,
                176400, 192000, 352800, 384000)
LIB = "NUS-NRZE-USA.usflib"
LIB_SHA = "fc2df92ac714e5bcd180b5069bcf4232dc60d9cd1fa3c42ca819b0f7c184e42a"


def frames(text):
    value = Decimal(0)
    for part in text.split(":"):
        value = value*60 + Decimal(part)
    return round(value*RATE)


def section(data):
    size = int.from_bytes(data[4:8], "little")
    if data[:4] != b"PSF!" or any(data[8:12]) or not 0 < size <= len(data) - 16:
        raise ValueError("Expected an uncompressed USF reserved section")
    return data[4:8] + data[16:16+size]


def songs(archive):
    tar = "C:/Windows/System32/tar.exe" if os.name == "nt" else "bsdtar"
    with tempfile.TemporaryDirectory(dir=WORK) as tmp:
        subprocess.run([tar, "-xf", archive.resolve(), LIB, "*.miniusf"], cwd=tmp, check=True)
        source = Path(tmp)
        data = (source/LIB).read_bytes()
        if hashlib.sha256(data).hexdigest() != LIB_SHA:
            raise ValueError("Expected the supplied NUS-NRZE-USA library")
        library = section(data)
        tracks = {}
        for f in sorted(source.glob("*.miniusf")):
            mini = f.read_bytes()
            tags = dict(row.split("=", 1) for row in mini.split(b"[TAG]", 1)[1].decode().splitlines()
                        if "=" in row)
            if tags["_lib"] != LIB or f.stem != tags["track"] + " " + tags["title"]:
                raise ValueError("miniUSF metadata mismatch")
            tracks[int(tags["track"])] = (f.stem, tags, section(mini))
        if sorted(tracks) != list(range(1, 13)):
            raise ValueError("Expected all 12 miniUSFs")
    return library, tracks


def build():
    lib = PROBE/"lazyusf2"
    exe = WORK/"rr64_log.exe"
    subprocess.run(["gcc", "-std=c11", "-O2", "-Wall", "-I", lib,
                    Path(__file__).with_name("rr64_log.c"), lib/"liblazyusf.a",
                    "-Wl,--wrap=alist_process", "-static", "-lz", "-lm", "-o", exe], check=True)
    return exe


def trace(exe, payload, tags):
    stop = frames(tags["length"])
    length = frames(tags["length"]) + frames(tags.get("fade", "0"))
    with tempfile.TemporaryDirectory(dir=WORK) as tmp:
        evt = Path(tmp)/"events.bin"
        proc = subprocess.run([exe, str(length), evt], input=payload, capture_output=True)
        if proc.returncode:
            raise RuntimeError(proc.stderr.decode(errors="replace"))
        events = np.fromfile(evt, "<u4").reshape(-1, 16)
    ai = np.frombuffer(proc.stdout, "<i2").reshape(-1, 2).copy()
    if (len(ai) != length or len(np.unique(events[:, 2])) != 1
            or len(np.unique(events[:, 3])) != 1 or len(np.unique(events[:, 5])) != 1
            or not np.all(events[:, 4] == 32768) or np.any(events[:, 8])
            or np.count_nonzero(events[:, 6] & 256) != 1):
        raise ValueError("Expected a single dry streaming voice at unit pitch")
    if stop < length:
        fade = np.linspace(1., 0., length - stop)[:, None]
        ai[stop:] = np.rint(ai[stop:] * fade).astype(np.int16)
    return ai, events, stop


def compact(ai, events, stop):
    """Use RSP ADPCM loop commands to locate the period to within one block.
    The initial volume ramp does not repeat. Confirm every reused stereo frame.
    """
    starts = events[events[:, 6] & 2 != 0, 0]
    if not len(starts):
        return ai, [(0, len(ai))], 0
    guess = int(starts[0]) - int(events[0, 0])
    ref = 2 * RATE
    b = ai[:stop].tobytes()
    pos = b.find(b[ref*4:(ref+2048)*4], (ref+guess-512)*4, (ref+guess+512+2048)*4)
    if pos < 0 or pos % 4:
        raise ValueError("ADPCM loop does not yield a recurring stereo signal")
    period = pos//4 - ref
    mismatch = np.flatnonzero(np.any(ai[:stop-period] != ai[period:stop], axis=1))
    first = 1 + int(mismatch[-1]) if mismatch.size else 0
    if first > RATE or first + period >= stop:
        raise ValueError("Unexpectedly short repeated region")
    prefix = first + period
    spans = [(0, prefix)]
    remaining = stop - prefix
    while remaining:
        n = min(period, remaining)
        spans.append((first, n))
        remaining -= n
    if len(ai) > stop:
        spans.append((prefix, len(ai)-stop))
    bank = np.concatenate((ai[:prefix], ai[stop:]))
    at = 0
    for src, count in spans:
        if not np.array_equal(bank[src:src+count], ai[at:at+count]):
            raise ValueError("Loop reconstruction failed")
        at += count
    if at != len(ai):
        raise ValueError("Bad span schedule")
    return bank, spans, period


def planes(bank):
    # Signed high and low bytes sum to L with no truncation. The SCSP core
    # sends a signed PCM8 sample b to the mixer as (b * gain) >> 4. The
    # final accumulator is shifted right by two. TL=160 yields gain 16.
    left, right = bank.T.astype(np.int32)
    high = (left+128) >> 8
    low = left - (high << 8)
    if high.min() < -128 or high.max() > 127:
        raise ValueError("SCSP high byte overflow")
    # +1.24% right gain using TL=107,137,224 on three slots which share
    # the same RAM. A low-level fourth signal handles exact stereo rounding.
    pred = ((high*160 >> 4) + (high*44 >> 4) + (low >> 4)) >> 2
    residual = right - left - pred
    if np.max(abs(residual)) > 31:
        raise ValueError("Unexpected stereo difference")
    return high.astype("i1"), low.astype("i1"), residual.astype("i1")


def block(out, kind, data):
    out.extend(struct.pack("<BBBI", 0x67, 0x66, kind, len(data)))
    out.extend(data)


def correction(out, residual):
    # The four most common corrections fit in two bits. Use small ordinary
    # blocks for the few exceptions to avoid restricting the exact result.
    block(out, 0x7f, struct.pack("<BBBBH4b", 0, 2, 8, 2, 4, -4, 0, 4, 8))
    exceptions = np.flatnonzero((residual < -1) | (residual > 2))
    i = 0
    for end in [*exceptions.tolist(), len(residual)]:
        if i < end:
            vals = np.pad((residual[i:end]+1).astype("u1"), (0, (i-end) % 4))
            packed = (vals[::4] << 6) | (vals[1::4] << 4) | (vals[2::4] << 2) | vals[3::4]
            hdr = struct.pack("<BIBBBH", 0, end-i, 8, 2, 2, 0)
            block(out, 0x46, hdr + packed.tobytes())
        if end < len(residual):
            block(out, 0x06, struct.pack("b", 4*int(residual[end])))
        i = end+1


def page_end(start, total):
    """Pick a point where all tested output clocks have consumed the same frame.

    libvgm runs the write at ceil(tick * hz / 44100). Its linear upsampler
    buffers through ceil(floor(previous_sample * RATE / hz * 2048) / 2048).
    A one-frame mismatch here would drop or repeat audio until the next key.
    """
    if total-start <= PAGE:
        return total
    for frame in range(start+PAGE, start+PAGE//2, -1):
        tick = frame*44100//RATE
        for hz in OUTPUT_RATES:
            prev = (tick*hz-1)//44100
            if (prev*RATE*2048//hz + 2047)//2048 != frame:
                break
        else:
            return frame
    raise ValueError(f"No common SCSP page boundary after {start}")


def encode(bank, spans, tags):
    buf = bytearray(0x100)
    buf[:4] = b"Vgm "
    tick = 0

    def u32(pos, val):
        struct.pack_into("<I", buf, pos, val)

    def reg(addr, val):
        buf.extend(struct.pack(">BHBBHB", 0xC5, addr, val >> 8, 0xC5, addr+1, val & 255))

    def wait(frame, final=False):
        nonlocal tick
        # A register write is applied at the first output sample reaching
        # its tick. The total file duration, in contrast, is rounded down.
        target = (frame*44100 + (RATE-1 if final else 0))//RATE
        _wait(buf, target-tick)
        tick = target

    u32(8, 0x171)
    u32(0x34, 0x100-0x34)
    u32(0xb8, RATE*512)
    buf[0x7c] = VOLUME
    high, low, residual = planes(bank)
    if len(bank)*3+2 > 0x1000000:
        raise ValueError("VGM bank address overflow")
    # The upper byte is correlated in time, unlike the low byte. Preserve
    # all 256 modulo differences; DEFLATE exploits their distribution.
    block(buf, 0x7f, struct.pack("<BBBBH", 1, 0, 8, 8, 256)+bytes(range(256)))
    block(buf, 0x46, struct.pack("<BIBBBH", 1, len(bank), 8, 8, 0, 0)+delta(high.tobytes()))
    block(buf, 6, low.tobytes())
    correction(buf, residual)
    # A player can request one extra source sample for interpolation at
    # EOF. Don't interpolate into previously used (or uninitialised) RAM.
    block(buf, 6, bytes(2))

    # Never depend on an old chip read pointer after a player seeks through
    # the command stream. Each page begins with a synchronous stop, reload
    # and restart of every plane. All writes occur on the same VGM tick.
    pos = begin = end = 0
    slots = [(0, 0, 0)] + [(1, 160, 0)]*4 + [(0, 107, 15), (0, 137, 15),
                                             (1, 224, 15), (2, 160, 15)]
    def keys(on):
        for slot in range(len(slots)):
            value = (8 if on else 0) | (16 if slot+1 == len(slots) else 0)
            buf.extend(struct.pack(">BHB", 0xc5, slot*32, value))

    total = sum(count for _,count in spans)
    for start, count in spans:
        while count:
            if pos == end:
                if pos:
                    wait(pos)
                    keys(False)
                begin, end = pos, page_end(pos, total)
            offset = pos - begin
            n = min(count, end-pos)
            for k in range(3):
                buf.extend(b"\x68\x66\x06")
                buf.extend((len(bank)*k+start).to_bytes(3, "little"))
                buf.extend((k*STRIDE+offset).to_bytes(3, "little"))
                buf.extend(n.to_bytes(3, "little"))
            if not pos:
                reg(0x400, 15)
                for slot, (plane, tl, pan) in enumerate(slots):
                    base = slot*32
                    addr = plane*STRIDE
                    reg(base+2, addr & 0xffff)
                    reg(base+4, 0)
                    reg(base+6, PAGE+2)
                    reg(base+8, 31)
                    reg(base+12, 0x100 | tl)
                    reg(base+16, 0)
                    reg(base+22, 0xe000 | pan << 8)
                    reg(base, 0x30 | addr >> 16)
            pos += n
            count -= n
            start += n
            if pos == total:
                for k in range(3):
                    buf.extend(b"\x68\x66\x06")
                    buf.extend((len(bank)*3).to_bytes(3, "little"))
                    buf.extend((k*STRIDE+pos-begin).to_bytes(3, "little"))
                    buf.extend(b"\x02\0\0")
            if pos == end:
                keys(True)
    wait(pos, final=True)
    for slot in range(len(slots)):
        reg(slot*32+22, 0)
    buf.append(0x66)
    u32(0x18, tick)
    u32(0x14, len(buf)-0x14)
    fields = [tags["title"], "", tags["game"], "", "Nintendo 64", "",
              tags["artist"], "", tags["year"], "Denjhang",
              "YMF292. 22047 Hz. Synchronized short pages, shared PCM and packed stereo correction."]
    gd3 = ("\0".join(fields) + "\0").encode("utf-16le")
    buf.extend(struct.pack("<4sII", b"Gd3 ", 0x100, len(gd3)) + gd3)
    u32(4, len(buf)-4)
    return bytes(buf)


def render(raw, rate):
    exe = PROBE/"libvgm/bin/vgm2wav-dsp.exe"
    with tempfile.TemporaryDirectory(dir=WORK) as tmp:
        src = Path(tmp)/"source.vgm"
        dest = Path(tmp)/"render.wav"
        src.write_bytes(raw)
        subprocess.run([exe, "--samplerate", str(rate), "--bps", "16", "--loops", "1",
                        "--fade", "0", src, dest], check=True, stdout=subprocess.DEVNULL,
                       stderr=subprocess.PIPE)
        with wave.open(str(dest), "rb") as wav:
            if (wav.getframerate(), wav.getsampwidth(), wav.getnchannels()) != (rate, 2, 2):
                raise ValueError("Unexpected renderer output format")
            return np.frombuffer(wav.readframes(wav.getnframes()), "<i2").reshape(-1, 2)


def verify(raw, ai):
    # Test alignment and source precision independently of the headroom
    # applied by the player's final volume stage.
    if raw[0x7c] != VOLUME:
        raise ValueError("Unexpected RR64 volume")
    rendered = render(raw[:0x7c] + b"\x40" + raw[0x7d:], RATE)
    if not np.array_equal(rendered, ai):
        n = min(len(rendered), len(ai))
        diff = rendered[:n].astype(int)-ai[:n]
        errors = np.flatnonzero(np.any(diff, axis=1))
        first = int(errors[0]) if errors.size else 0
        raise ValueError(f"Render mismatch {len(rendered)}/{len(ai)}, "
                         f"max={np.max(abs(diff),axis=0)}, n={errors.size}, first={first}, "
                         f"got={rendered[first:first+4]}, expected={ai[first:first+4]}")
    # PlayerA uses either 16 or 8 fractional bits for the final gain,
    # depending on VOLCALC64. Require a whole-file match to one build.
    actual = render(raw, RATE)
    gain = int(65536 * 2**(VOLUME/32) + .5)
    if not any(np.array_equal(actual, (ai.astype(np.int64)*(gain >> cut)) >> (18-cut))
               for cut in (0,8)):
        raise ValueError("Unexpected sample or level in release file")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--out", type=Path, default=WORK/"final")
    parser.add_argument("--jobs", type=int, default=3)
    parser.add_argument("--tracks", nargs="+", type=int)
    args = parser.parse_args()
    WORK.mkdir(exist_ok=True, parents=True)
    archive = args.archive or next((ROOT/"local/roms/N64").glob("Ridge Racer 64*.7z"))
    library, tracks = songs(archive)
    exe = build()
    args.out.mkdir(parents=True, exist_ok=True)

    def convert(index):
        name, tags, mini = tracks[index]
        ai, events, stop = trace(exe, library+mini, tags)
        bank, spans, period = compact(ai, events, stop)
        raw = encode(bank, spans, tags)
        verify(raw, ai)
        packed = pack(raw, gzip.compress(raw, compresslevel=9, mtime=0))
        if gzip.decompress(packed) != raw:
            raise ValueError("VGZ round trip failed")
        (args.out / (name+".vgm")).write_bytes(raw)
        (args.out / (name+".vgz")).write_bytes(packed)
        result = dict(track=index, title=tags["title"], artist=tags["artist"], length=tags["length"],
                      fade=tags.get("fade", "0"), frames=len(ai), bank_frames=len(bank),
                      loop_frames=period, events=len(events), peak=int(np.max(abs(ai.astype("i4")))),
                      pcm_sha256=hashlib.sha256(ai.tobytes()).hexdigest(),
                      vgm=len(raw), vgz=len(packed), verified=True, volume=VOLUME,
                      max_page_frames=PAGE)
        print(name, len(raw), len(packed), len(ai), "stereo frames matched", flush=True)
        return result

    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        results = list(pool.map(convert, args.tracks or sorted(tracks)))
    (args.out/"verification.json").write_text(json.dumps(results, indent=2)+"\n", encoding="utf-8")


if __name__ == "__main__":
    main()
