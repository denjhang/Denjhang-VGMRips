"""Convert the supplied Japanese Ogre Battle 64 USF opening to a YMF292 VGM.

The N64 renders the individual instruments, envelope changes and send levels.
Three circular PCM slots carry L, R and the effect input. The SCSP runs the
room in real time. No precomputed wet signal is stored in the file.
"""
import argparse
import hashlib
from pathlib import Path
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
import wave

import numpy as np

from ymz280 import _wait

ROOT = Path(__file__).resolve().parents[2]
PROBE = ROOT / ".tools/ob64-probe"
WORK = PROBE / "overture"
RATE = 32006
LATENCY = 3 * 184
HALF = 16384
STAGES = [(0, 2640, 9830), (880, 2160, 3276), (2640, 3640, 3276)]
GAME = "Ogre Battle 64 - Person of Lordly Caliber"
LIB_SHA = "d9589b99265a1e09040d93edfc17c2594225d2d60c191dbd3b3f590e3713387d"


class DSP:
    """Minimal MPRO assembler. RAM reads and writes are restricted to odd steps."""
    def __init__(self):
        self.code, self.coefs, self.taps = [], [], []

    def emit(self, tra=0, twt=None, ira=None, iwt=None, coef=0, b=2, read=None, write=None, ewt=None):
        # b=2 zero, b=1 previous ACC, b=5 negative previous ACC.
        # The shifter converts the *preceding* ACC for TEMP, RAM and effect writes.
        assert -4096 <= coef <= 4095
        if coef not in self.coefs:
            self.coefs.append(coef)
        w0 = tra << 8
        w1 = 0x2000
        w2 = b
        w3 = self.coefs.index(coef) << 9
        if twt is not None:
            w0 |= 0x80 | twt
        if ira is not None:
            w1 |= 0x8000 | (ira << 6)
        if iwt is not None:
            w1 |= 0x20 | iwt
        if ewt is not None:
            w2 |= 0x1000 | (ewt << 8)
        if (read is not None) or (write is not None):
            assert len(self.code) % 2 and (read is None) != (write is None)
            tap = read if read is not None else write
            if tap not in self.taps:
                self.taps.append(tap)
            w2 |= 0x2000 if read is not None else 0x4000
            w3 |= 0x8000 | self.taps.index(tap) << 2  # NOFL raw signed 16-bit
        self.code.append((w0, w1, w2, w3))

    def odd(self):
        if not len(self.code) % 2:
            self.emit(b=1)  # preserve ACC

    def read(self, delay, mem):
        self.odd()
        self.emit(read=delay)
        self.emit()
        self.emit(iwt=mem)

    def write(self, delay):
        self.odd()
        self.emit(write=delay)

    def add_product(self, base, source, coeff, dst):
        # Samples are Q8. Split g/32768 exactly into coarse/4096 and
        # remainder/4096 times X/8. TEMP[0] stores X/8 without loss.
        # Pick a multiple of 16 for the coarse coefficient so that A*hi/16
        # is integral for every signed PCM16 input. Only one product rounds.
        hi = 16 * round(coeff / 128)
        lo = coeff - 8 * hi
        self.emit(ira=source, coef=512)
        self.emit(twt=0, ira=base, coef=-4096)
        self.emit(ira=source, coef=hi, b=5)
        self.emit(tra=0, coef=lo, b=1)
        self.write(dst)

    def build(self, sends=()):
        if sends:
            # Groups of instrument slots use different room-send gains.
            for i, gain in enumerate(sends):
                self.emit(ira=0x20+i, coef=round(4096*gain), b=1 if i else 2)
            self.write(5003)
            self.read(5003, 4)
        for i, (a, b, gain) in enumerate(STAGES):
            x = 0 if i else (4 if sends else 0x20)
            if i:
                self.read(a, x)
            self.read(b, 1)
            self.add_product(1, x, -gain, b)
            # Re-read the 16-bit RAM result to preserve the N64 truncation.
            self.read(b, 1)
            self.add_product(x, 1, gain, a)
            if i:
                # TEMP[0] is still MEMS[1]/8 from the preceding add_product.
                self.emit(ira=1, coef=2048)
                self.emit(tra=0, coef=-1, b=1)
                # Round each return to PCM16 before adding it. The two
                # scratch words lie beyond the last live delay (3760).
                self.write(5000 + i)
                self.read(5000 + i, i + 1)
        self.read(0, 0)
        self.read(3760, 1)
        self.emit(ira=0, coef=-4096)
        self.emit(ira=1, coef=1000, b=5)
        self.write(0)
        # N64 MIXER multiplies the combined effect by 32767/32768.
        # TEMP[1] = wet, TEMP[2] = wet/8. Shift only after subtracting
        # the fine part so negative and positive samples round as on N64.
        self.emit(ira=2, coef=-4096)
        self.emit(ira=3, coef=-4096, b=1)
        self.emit(b=5)
        self.emit(twt=1)
        self.emit(tra=1, coef=512)
        self.emit(twt=2, tra=1, coef=-4096)
        self.emit(tra=2, coef=-1, b=5)
        self.emit(ewt=0)
        assert len(self.code) <= 126 and len(self.taps) <= 32 and len(self.coefs) <= 64
        return self


def load_input(archive):
    def read(name):
        tar = "C:/Windows/System32/tar.exe" if sys.platform == "win32" else "bsdtar"
        return subprocess.check_output([tar, "-xOf", archive, name])

    def section(data):
        length = int.from_bytes(data[4:8], "little")
        if data[:4] != b"PSF!" or length + 16 > len(data) or any(data[8:12]):
            raise ValueError("Expected USF with reserved section only")
        return data[4:8] + data[16:16+length]

    lib = read("NUS-NOBJ-JPN.usflib")
    if hashlib.sha256(lib).hexdigest() != LIB_SHA:
        raise ValueError("This converter targets the Japanese Rev 1 library")
    track = read("01 Overture.miniusf")
    tags = dict(line.split("=", 1) for line in track.split(b"[TAG]")[1].decode().splitlines() if "=" in line)
    if tags.get("_lib") != "NUS-NOBJ-JPN.usflib" or tags.get("title") != "Overture":
        raise ValueError("Unexpected track")
    return section(lib) + section(track), tags


def extract(payload, frames):
    lib = PROBE / "lazyusf2"
    exe = WORK / "ob64_log.exe"
    subprocess.run(["gcc", "-std=c11", "-O2", "-Wall", "-I", lib,
                    Path(__file__).with_name("ob64_log.c"), lib / "liblazyusf.a",
                    "-Wl,--wrap=alist_process", "-static", "-lz", "-lm", "-o", exe], check=True)
    return subprocess.check_output([exe, str(frames)], input=payload)


def unpack(raw, frames):
    ai = np.frombuffer(raw, "<i2", offset=len(raw)-frames*4).reshape(-1, 2)
    bus = np.frombuffer(raw, "<i2", count=len(raw)//2-frames*2).reshape(-1, 6)
    if len(bus) < frames-LATENCY or len(bus) % 184:
        raise ValueError("Incomplete task stream")
    bus = np.pad(bus[:frames-LATENCY], ((LATENCY, 0), (0, 0)))
    if not np.array_equal(ai, bus[:, 4:]):
        raise ValueError("Unexpected delay between the RSP and the audio interface")
    final = bus[:, :2].astype(np.int32) + ((bus[:, 3:4].astype(np.int32) * 32767) >> 15)
    if not np.array_equal(final.clip(-32768, 32767), ai):
        raise ValueError("Unexpected effect return mix")
    return bus, ai


def encode(streams, tags):
    if streams.ndim != 2 or streams.shape[1] != 3 or not len(streams):
        raise ValueError("Expected three PCM buses")
    dsp = DSP().build()
    buf = bytearray(256)
    tick = 0

    def u32(addr, value):
        struct.pack_into("<I", buf, addr, value)

    def write(addr, byte):
        buf.extend(struct.pack(">BHB", 0xC5, addr, byte))

    def reg(addr, val):
        write(addr, (val >> 8) & 255)
        write(addr+1, val & 255)

    def memory(addr, data):
        if addr + len(data) > 0x80000:
            raise ValueError("SCSP RAM overflow")
        buf.extend(b"\x67\x66\xe0" + struct.pack("<II", 4 + len(data), addr))
        buf.extend(data)

    def wait_to(frame):
        nonlocal tick
        target = (frame * 44100 + RATE // 2) // RATE
        if target < tick:
            raise ValueError("Timing error")
        _wait(buf, target - tick)
        tick = target

    buf[:4] = b"Vgm "
    u32(8, 0x171)
    u32(0x34, 0x100-0x34)
    u32(0xB8, RATE*512)
    buf[0x7C] = 64  # undo libvgm's default 1/4 gain for SCSP
    memory(0, bytes(0x4000))
    reg(0x400, 15)
    reg(0x402, 0)
    for i, coef in enumerate(dsp.coefs):
        reg(0x700 + i*2, coef*8)
    for i, tap in enumerate(dsp.taps):
        reg(0x780 + i*2, tap)
    for i, op in enumerate(dsp.code):
        for j, word in enumerate(op):
            reg(0x800 + 8*i + 2*j, word)
    reg(0xBF0, 0)
    reg(0xBFE, 0)

    starts = [0x4000 + i * 4 * HALF for i in range(3)]

    def page(k):
        block = streams[k*HALF:(k+1)*HALF]
        for ch, start in enumerate(starts):
            data = block[:, ch].astype(">i2").tobytes()
            memory(start + (k % 2)*2*HALF, data.ljust(2*HALF, b"\0"))

    page(0)
    page(1)
    for ch, start in enumerate(starts):
        base = ch * 32
        reg(base+2, start)
        reg(base+4, 0)
        reg(base+6, 2*HALF)
        reg(base+8, 31)
        reg(base+12, 0x100)
        reg(base+16, 0)
        reg(base+20, 7 if ch == 2 else 0)
        # EFREG0 is centered. Neither dry channel feeds MIXS0.
        reg(base+22, [0xFFE0, 0xEF00, 0][ch])
        reg(base, 0x820 | (start >> 16))
    write(0, 0x18)  # latch all key-ons at once
    for k in range(2, (len(streams)+HALF-1)//HALF):
        wait_to(k*HALF - HALF//2)  # halfway through the other page
        page(k)
    wait_to(len(streams))
    for ch in range(3):
        reg(ch*32+22, 0)  # prevent stale circular PCM in a host's EOF tail
    buf.append(0x66)
    u32(0x18, tick)
    u32(0x14, len(buf)-0x14)
    fields = [tags["title"], "", tags["game"], "", "Nintendo 64", "",
              tags["artist"], "", tags["year"], "",
              "SCSP PCM16 + live DSP. Enable the YMF292 DSP in the player."]
    gd3 = ("\0".join(fields) + "\0").encode("utf-16le")
    buf.extend(struct.pack("<4sII", b"Gd3 ", 0x100, len(gd3)) + gd3)
    u32(4, len(buf)-4)
    return bytes(buf)



def verify(vgm, bus):
    """Compare both the dry paths and the DSP mix with the same USF capture."""
    with TemporaryDirectory(dir=WORK) as temp:
        source = Path(temp) / "test.vgm"
        output = Path(temp) / "test.wav"
        source.write_bytes(vgm)
        for core, expected in (("vgm2wav", bus[:, :2]), ("vgm2wav-dsp", bus[:, 4:])):
            exe = PROBE / "libvgm/bin" / (core + ".exe")
            subprocess.run([exe, "--samplerate", str(RATE), "--bps", "16", "--loops", "1",
                            "--fade", "0", source, output], check=True, stdout=subprocess.DEVNULL)
            with wave.open(str(output), "rb") as wav:
                if (wav.getframerate(), wav.getsampwidth(), wav.getnchannels()) != (RATE, 2, 2):
                    raise ValueError("Unexpected renderer output format")
                actual = np.frombuffer(wav.readframes(wav.getnframes()), "<i2").reshape(-1, 2)
            if not np.array_equal(actual, expected):
                raise ValueError(f"{core} output differs from source")
            print(f"{core} matched all {len(expected)} stereo frames")
            output.unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--output", type=Path, default=ROOT / "local/reports/ogre64/reference/01 Overture - PCM16.vgm")
    parser.add_argument("--verify", action="store_true", help="verify both local libvgm renders before writing")
    args = parser.parse_args()
    archive = args.archive or next((ROOT / "local/roms/N64").glob("Ogre Battle 64*.7z"))
    WORK.mkdir(exist_ok=True, parents=True)
    payload, tags = load_input(archive)
    # The tag ends at 65 s. One more second captures the remaining decay.
    frames = 66 * RATE
    raw = extract(payload, frames)
    bus, _ = unpack(raw, frames)
    vgm = encode(bus[:, :3], tags)
    if args.verify:
        verify(vgm, bus)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(vgm)
    print(args.output, len(vgm), "bytes")


if __name__ == "__main__":
    main()
