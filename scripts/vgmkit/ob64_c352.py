"""Build the supplied Overture as Namco C352 instrument logs.

Run python scripts/vgmkit/ob64_c352.py --verify from the repository root.
Both versions use the same decoded N64 samples and dry notes. In the room
version each book lives on just one of the two chips. Free voices replay
send envelopes at measured delays. No rendered audio bus enters either ROM.
"""
import argparse
from collections import Counter
import gzip
from pathlib import Path
import struct
import subprocess
import wave

import numpy as np

from ob64 import PROBE, RATE, WORK
from ob64_events import BLOCK, load_song
from ymz280 import _wait

OUT = PROBE / "compact-c352"
END = RATE * 66
# Strongest reflections in the measured room response, relative to the
# mono send impulse of 22626. Negative coefficients invert both front DACs.
TAPS = ((2160, 10190), (3640, 10131), (1000, -3370),
        (4800, 2964), (6280, 2973), (5920, 2251), (7400, 2112))


def mulaw(pcm):
    """Nearest entry in C352's own sign/asymmetric magnitude table."""
    positive = np.cumsum([0] + [1]*16 + [2]*8 + [4]*24 + [8]*52 + [16]*27) * 32
    table = np.r_[positive, -positive - 32]
    order = np.argsort(table)
    mid = (table[order[:-1]] + table[order[1:]]) // 2
    return order[np.searchsorted(mid, pcm)].astype('u1').tobytes()


def partition(notes, bank, room):
    """Balance concurrent voices, keeping all copies of each wave on one chip."""
    demand = {b: np.zeros(END // BLOCK + 32, dtype=np.int32) for b in bank}
    for n in notes:
        t = n.start // BLOCK
        level = n.gain.max(axis=1)
        demand[n.book][t:t+len(level)] += (level > .001)
    owners = {}
    diff = np.zeros_like(next(iter(demand.values())))
    for b in sorted(demand, key=lambda k: -np.sum(demand[k]**2)):
        side = int(room and np.sum(diff*demand[b]) > 0)
        diff += (-1 if side else 1) * demand[b]
        owners[b] = side
    return owners


def voices(notes, bank, room):
    """Keep every direct voice, then fit the strongest reflections first."""
    owners = partition(notes, bank, room)
    # Block size and delays are all multiples of eight native frames.
    used = np.zeros((2, END // 8 + 1), dtype='u1')
    selected, echoes = [], []
    scales = {b: max(1., np.abs(w.pcm.astype(float)).max()/31232)
              for b, w in bank.items()}
    for n in notes:
        if np.any(n.pitch != n.pitch[0]):
            raise ValueError("Overture expects fixed pitch within each note")
        side = owners[n.book]
        for delay, level in ((0, 0),) + (TAPS if room else ()):
            start = n.start + delay
            if start >= END:
                continue
            gain = n.gain[:, :2] if not delay else n.gain[:, 2:] * (abs(level)/22626)
            raw = gain * (512 * scales[n.book])
            # At higher send levels, one hardware step either way is a small
            # change. Keep finer resolution at low volume and for all dry notes.
            quantum = np.where(raw >= 17, 2, 1) if delay else 1
            vol = (np.rint(raw / quantum) * quantum).astype(np.int32)
            audible = np.flatnonzero(vol.max(axis=1))
            if not len(audible):
                continue
            if vol.max() > 255:
                raise ValueError("C352 volume overflow")
            vol = vol[:audible[-1]+1]
            if delay:
                # Reclaim a tap once its remaining RMS is below about -50 dBFS.
                # Use a short fade so a recycled voice never ends at full gain.
                loud = np.flatnonzero(gain[:, 0] * n.rms >= 100)
                if not len(loud):
                    continue
                cut = int(loud[-1]) + 5
                if cut < len(vol):
                    vol = vol[:cut]
                    vol[-4:, 0] = np.rint(vol[-4:, 0] * [.8, .6, .4, .2])
            end = min(END, start + len(vol)*BLOCK)
            packed = vol[:, 0] * 256 + vol[:, -1]
            voice = (start, end, side, n.book, int(n.pitch[0]), packed, delay, level < 0)
            span = used[side, start//8:(end+7)//8]
            if not delay:
                span += 1
                selected.append(voice)
            else:
                power = np.mean((n.rms[:len(vol)] * gain[:len(vol), 0])**2)
                echoes.append((power, voice, span))
    for _, voice, span in sorted(echoes, key=lambda item: -item[0]):
        if span.max() < 32:
            span += 1
            selected.append(voice)
    print("Peak voices per chip", used.max(axis=1), "starts by delay",
          dict(Counter(v[6] for v in selected)))
    return sorted(selected, key=lambda voice: voice[0]), scales


def samples(buf, bank, selected, scales):
    """Pack the C352 ROM. Omit the gaps between its 64 KiB pages in the log."""
    needed = {}
    for start, end, side, book, pitch, *_ in selected:
        frames = (end-start)*pitch//32768 + 8
        needed[book] = side, max(needed.get(book, (0, 0))[1], frames)
    pages, patches = [[], []], {}
    for b in sorted(needed, key=lambda k: -min(needed[k][1], len(bank[k].pcm))):
        side, length = needed[b]
        pcm = bank[b].pcm[:length]
        loop = bank[b].loop if length >= len(bank[b].pcm) else None
        size = len(pcm) + int(loop is None)
        if size > 65536:
            raise ValueError("Wave too long for one C352 bank")
        rom = pages[side]
        page = next((j for j, data in enumerate(rom) if len(data)+size <= 65536), len(rom))
        if page == len(rom):
            rom.append(bytearray())
        offset = len(rom[page])
        patches[b] = (page, offset, offset+size-1, None if loop is None else offset+loop)
        rom[page].extend(mulaw(pcm / scales[b]))
        if loop is None:
            rom[page].append(0)
    for side, rom in enumerate(pages):
        for page, data in enumerate(rom):
            buf.extend(b"\x67\x66\x92" + struct.pack("<III", (side << 31) | (len(data)+8),
                       len(rom)*65536, page*65536) + data)
    print("Wave count", len(patches), "ROM bytes", sum(map(len, pages[0]+pages[1])))
    return patches


def encode(notes, bank, tags, room=True):
    selected, scales = voices(notes, bank, room)
    buf = bytearray(256)
    struct.pack_into("<4sII", buf, 0, b"Vgm ", 0, 0x171)
    struct.pack_into("<I", buf, 0x18, 66*44100)
    struct.pack_into("<I", buf, 0x34, 256-0x34)
    # Clock / 288 = 2 * 32006 Hz. Q15 source pitch maps directly to FREQ.
    buf[0xd6] = 72
    struct.pack_into("<I", buf, 0xdc, RATE*2*288 | (int(room) << 30))
    # libvgm's default is 1/4 for a single C352 and 1/8 per chip for two.
    # Double the hardware volume resolution and leave some peak headroom.
    buf[0x7c] = (64 if room else 32) - 3
    patches = samples(buf, bank, selected, scales)
    events = []
    available = [[0]*32, [0]*32]
    last_book = [[None]*32, [None]*32]
    for start, end, side, book, pitch, vol, delay, invert in selected:
        # Prefer an idle channel whose bank and loop registers already match.
        free = [i for i in range(32) if available[side][i] <= start]
        ch = next((i for i in free if last_book[side][i] == book), free[0])
        last_book[side][ch] = book
        available[side][ch] = end
        base = (side << 15) + ch*8
        for j, val in enumerate(patches[book], 4):
            if val is not None:
                events.append((start, base+j, val))
        # The first two output frames are in the N64 interpolator's zero pad.
        # Adjust the C352 phase there to center the two chip samples per frame.
        events.append((start, base+2, round(pitch*.625+16384)))
        events.append((start+2, base+2, pitch))
        flags = 0x4008 | (2 if patches[book][3] is not None else 0) | (0x180 if invert else 0)
        events.append((start, base+3, flags))
        for i in np.flatnonzero(np.r_[True, vol[:-1] != vol[1:]]):
            t = start + int(i)*BLOCK
            if t < end:
                events.append((t, base, int(vol[i])))
        events.append((end, base+3, 0x2000))

    # Stable time ordering makes a retrigger override the preceding key-off.
    regs, pending = {}, set()
    tick = 0
    for frame, reg, value in sorted(events, key=lambda e: e[0]) + [(END, None, None)]:
        # Align the 44.1 kHz player with the reference SCSP upsampler.
        target = frame*44100//RATE + int(reg is not None)
        if target != tick or reg is None:
            for chip in sorted(pending):
                buf.extend(struct.pack(">BHH", 0xe1, chip | 0x202, 0))
            pending.clear()
            _wait(buf, target-tick)
            tick = target
        if reg is None:
            break
        if reg % 8 == 3:
            pending.add(reg & 0x8000)
        elif regs.get(reg) == value:
            continue
        regs[reg] = value
        buf.extend(struct.pack(">BHH", 0xe1, reg, value))
    buf.append(0x66)
    struct.pack_into("<I", buf, 0x14, len(buf)-0x14)
    desc = "Dual C352 with voice delays" if room else "C352 dry"
    fields = [tags["title"], "", tags["game"], "", "Nintendo 64", "",
              tags["artist"], "", tags["year"], "", desc + ". C352 mu-law samples."]
    data = ("\0".join(fields)+"\0").encode("utf-16le")
    buf.extend(struct.pack("<4sII", b"Gd3 ", 0x100, len(data))+data)
    struct.pack_into("<I", buf, 4, len(buf)-4)
    return bytes(buf)


def verify(path, room):
    wav = path.with_suffix(".wav")
    subprocess.run([PROBE/"libvgm/bin/vgm2wav.exe", "--samplerate", str(RATE),
                    "--bps", "16", "--loops", "1", "--fade", "0", path, wav],
                   check=True, stdout=subprocess.DEVNULL)
    with wave.open(str(wav), "rb") as stream:
        if stream.getparams()[:4] != (2, 2, RATE, END):
            raise ValueError("Unexpected render format")
        y = np.frombuffer(stream.readframes(END), "<i2").reshape(-1, 2).astype(float)
    bus = np.load(WORK/"buses.npy")
    ref = (bus[:, 4:] if room else bus[:, :2]).astype(float)
    # The above tick alignment puts the native-rate render one frame later.
    ref, y = ref[:-1], y[1:]
    scale = (ref*y).sum() / (y*y).sum()
    score = 10*np.log10((ref**2).sum() / ((scale*y-ref)**2).sum())
    print(f"{path.name} peak {abs(y).max():.0f}, RMS {y.std():.1f}, "
          f"fit gain {scale:.5f}, aligned by 1 frame, residual SNR {score:.2f} dB")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=OUT)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    args.output_dir.mkdir(exist_ok=True, parents=True)
    song = load_song()
    for room, title in ((False, "C352-dry"), (True, "C352")):
        path = args.output_dir / (title + ".vgm")
        data = encode(*song, room=room)
        path.write_bytes(data)
        archive = path.with_suffix(".vgz")
        archive.write_bytes(gzip.compress(data, compresslevel=9, mtime=0))
        print(path, len(data), "bytes,", archive.stat().st_size, "bytes compressed")
        if args.verify:
            verify(path, room)


if __name__ == "__main__":
    main()
