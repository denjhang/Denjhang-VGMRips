"""Resident instrument-bank version of the supplied Japanese Overture.

One YMF292, with a 16 KiB delay ring and a static PCM bank. Loop
periods are integer on the new sample grid. The slot pitch error is fed
back to the following blocks, independently of envelope changes.
"""
import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
import gzip
import math
from pathlib import Path
import re
import struct

import numpy as np

from ob64 import DSP, PROBE, RATE
from ob64_events import BLOCK, load_song
from ymz280 import _wait

END = RATE * 66
DELAY = 0x4000
ROOM = (0.54, 0.58, 0.62, 0.655, 0.68, 0.705, 0.73, 0.755,
        0.785, 0.815, 0.85, 0.88, 0.91, 0.94, 0.965, 0.995)
OUT = PROBE / "compact-scsp"
TL = np.array([sum(d for i, d in enumerate((.4, .8, 1.5, 3, 6, 12, 24, 48)) if v >> i & 1)
               for v in range(256)])
LEVELS = 10 ** (-TL / 20)
PAN = 10 ** (-3 * np.arange(16) / 20)
PAN[-1] = 0
PANS = np.vstack((np.column_stack((PAN, np.ones(16))), np.column_stack((np.ones(16), PAN))))


@dataclass
class Patch:
    start: int
    length: int
    loop: int
    ratio: float
    scale: float
    pcm16: bool = False


def source_lengths(notes, bank):
    # The original driver leaves inaudible looping voices alive. Keep every
    # attack, truncate only trailing zero-gain blocks and unvisited PCM tails.
    stop = Counter()
    for n in notes:
        n.blocks = int(np.flatnonzero(n.gain.max(axis=1) > 0)[-1])+1
        n.power = float(np.sum((n.gain * n.rms[:, None])**2))
        end = math.ceil(BLOCK*int(n.pitch[:n.blocks].sum())/32768)+16
        stop[n.book] = max(stop[n.book], min(end, len(bank[n.book].pcm)))
    return stop


def choose_sizes(notes, bank, stop, capacity):
    # Rate-distortion choices for piecewise linear interpolation. Emphasize
    # loud, bright instruments. The residual of fitting a sinusoid to a
    # triangular interpolation basis is 1 - sinc(f)^4 / Gram(f).
    powers = Counter()
    for n in notes:
        powers[n.book] += n.power
    candidates = {}
    for book, w in bank.items():
        pcm = w.pcm[:stop[book]]
        period = len(pcm)-w.loop if len(pcm) == len(w.pcm) and w.loop is not None else len(pcm)
        spectrum = abs(np.fft.rfft(pcm, n=1 << (len(pcm)-1).bit_length()))**2
        bins = np.linspace(0, 1, len(spectrum))
        energy = np.histogram(bins, bins=512, range=(0., 1.), weights=spectrum)[0]
        energy *= powers[book]/energy.sum()
        freq = (np.arange(512)+.5)/512
        energy *= (.8 + .2*np.cos(np.pi*freq))**2
        lengths = np.unique(np.rint(np.linspace(.19, 1., 165)*period).astype(int))
        ratios = lengths/period
        costs = np.ceil(len(pcm)*ratios).astype(int) + 1
        f = freq[None, :] / (2*ratios[:, None])
        loss = np.where(f < .5, 1 - 3*np.sinc(f)**4/(2+np.cos(2*np.pi*f)), 1.)
        err = (loss*energy).sum(axis=1)
        candidates[book] = (period, lengths, costs, err)

    def select(price):
        picks = {}
        size = 0
        for book, (_, lengths, costs, err) in candidates.items():
            i = np.argmin(err + price*costs)
            size += int(costs[i])
            picks[book] = int(lengths[i])
        return size, picks

    # Leave a small margin for choosing integer loop lengths with good
    # pitch resolution and for an interpolation guard after each waveform.
    lo, hi = 0., 1.e9
    for _ in range(70):
        mid = (lo+hi)*.5
        if select(mid)[0] > capacity:
            lo = mid
        else:
            hi = mid
    size, picks = select(hi)
    if size > capacity:
        raise ValueError("Bank budget too small")
    ratios = {}
    for book, count in picks.items():
        period = candidates[book][0]
        tones = defaultdict(float)
        for n in notes:
            if n.book == book:
                tones[int(n.pitch[0])] += math.sqrt(n.power)
        grid = np.arange(max(1, round(count*.975)), count+1)
        steps = grid[:, None] / period * np.array(list(tones))[None, :] / 8
        units = np.maximum(1, 2.**(np.floor(np.log2(steps))-10))
        delta = np.abs(steps - np.round(steps/units)*units)
        loss = (delta*np.array(list(tones.values()))).sum(axis=1)/sum(tones.values())
        best = int(grid[np.argmin(loss + 2.0*(1-grid/count))])
        ratios[book] = best/period
    return ratios


def resampler_kernel():
    source = (PROBE/"lazyusf2/rsp_hle/audio.c").read_text()
    table = source.split("RESAMPLE_LUT", 1)[1].split("};", 1)[0]
    values = [int(s, 16) for s in re.findall(r"0x[0-9a-fA-F]{4}", table)]
    return np.array(values, dtype=np.uint16).view(np.int16).reshape(64, 4)/32768.


def fit_wave(pcm, loop, ratio, kernel):
    # Project the original four-tap interleaved phases onto the actual
    # piecewise-linear SCSP basis. Solve its tridiagonal normal equations
    # with a short symmetric inverse FIR. Wrap the end into the loop.
    length = math.ceil(len(pcm)*ratio)
    period = round((len(pcm)-loop)*ratio) if loop is not None else 0
    if length > 65534 or (loop is not None and period < 2):
        raise ValueError("Invalid SCSP loop")
    idx = np.arange(-40, math.ceil((length+16)/ratio)+4)
    if period:
        idx[idx >= len(pcm)] = loop + (idx[idx >= len(pcm)]-loop) % (len(pcm)-loop)
    source = np.where((idx >= 0) & (idx < len(pcm)), pcm[idx.clip(0, len(pcm)-1)], 0)
    grid = np.arange(-64, math.ceil((length+12)*8/ratio))
    ix = grid//8 + 40
    x = np.zeros(len(grid))
    for j in range(4):
        x += source[ix+j-1] * kernel[(grid % 8)*8, j]
    coord = grid*ratio/8+12
    floor = coord.astype(int)
    frac = coord-floor
    b = np.bincount(floor, x*(1-frac), minlength=length+26)
    b += np.bincount(floor+1, x*frac, minlength=len(b))
    inverse = np.sqrt(3)*(np.sqrt(3)-2)**np.abs(np.arange(-9, 10))
    value = np.convolve(b*(ratio/8), inverse, mode="same")[12:12+length]
    scale = np.max(abs(value))/(127*256)
    data = np.rint(value/(256*scale)).clip(-127, 127).astype(np.int8)
    return data.tobytes(), length-period if period else 0, scale


def make_bank(notes, bank, capacity, repair=None):
    stop = source_lengths(notes, bank)
    ratios = choose_sizes(notes, bank, stop, capacity)
    if repair:
        repair.protect(notes, bank, stop, ratios)
    kernel = resampler_kernel()
    image = bytearray()
    patches = {}
    for book in sorted(bank):
        wave = bank[book]
        pcm = wave.pcm[:stop[book]]
        data, loop, scale = fit_wave(pcm, wave.loop if len(pcm) == len(wave.pcm) else None,
                                     ratios[book], kernel)
        pcm16 = False
        length = len(data)
        if repair:
            data, scale, pcm16 = repair.wave(book, data, scale, ratios[book], loop, pcm)
            if pcm16 and len(image) % 2:
                image.append(0)
        patches[book] = Patch(DELAY+len(image), length, loop, ratios[book], scale, pcm16)
        image.extend(data)
        image.extend(bytes(2 if pcm16 else 1))
    if (not repair and len(image) > capacity) or DELAY+len(image) > 0x80000:
        raise ValueError("SCSP sound RAM overflow")
    return patches, image


def pitch_steps(rate):
    # Return bounding FNS codes and their exact Q12 increments as used by
    # libvgm. Low octaves have fewer than 10 effective fractional bits.
    octave = math.floor(math.log2(rate))
    def encode(fn):
        o = octave
        if fn >= 2048:
            fn = 1024
            o += 1
        return ((o & 15) << 11) | (fn-1024), int(fn*2.**(o+2))
    fn = 1024*rate / 2.**octave
    step = max(1, 1 << max(0, -octave-2))
    lower = math.floor(fn/step)*step
    return encode(lower), encode(lower+step)


def envelope(target, rms, floor):
    """Group adjacent blocks when a single TL satisfies every block.

    The tolerance is relative at high levels and absolute in the tails.
    Pick the least-squares level in each run, weighted by source energy.
    """
    err = .024*target + floor/np.maximum(1, rms)
    left = np.searchsorted(-LEVELS, -target-err).clip(0, 255)
    right = (np.searchsorted(-LEVELS, -target+err, side="right")-1).clip(0, 255)
    groups = [0]
    limits = []
    lo, hi = 0, 255
    for i, (l, r) in enumerate(zip(left.tolist(), right.tolist())):
        if l > hi or r < lo:
            limits.append((lo, hi))
            groups.append(i)
            lo, hi = 0, 255
        lo, hi = max(lo, l), min(hi, r)
    limits.append((lo, hi))
    weights = rms*rms
    mean = np.add.reduceat(target*weights, groups)/np.maximum(1, np.add.reduceat(weights, groups))
    values = np.searchsorted(-(LEVELS[1:]+LEVELS[:-1])*.5, -mean)
    values = np.clip(values, *np.array(limits).T)
    return np.repeat(values, np.diff(groups+[len(target)]))


def slot_controls(note, patch, tolerance, floor, trim=.945):
    gain = note.gain[:note.blocks]
    # Choose one stereo pan and one effect bus per note by fitting the
    # actual dry and effect-send levels. Preserve total dry energy.
    level = np.sqrt(np.sum(gain[:, :2]**2, axis=1))
    direction = np.sum(gain * note.rms[:note.blocks, None], axis=0)
    norm = np.linalg.norm(PANS, axis=1)
    pan = int(np.argmax((PANS[:, 0]*direction[0]+PANS[:, 1]*direction[1])/norm))
    amplitude = level/norm[pan]
    direct = 7
    dry_norm = np.linalg.norm(direction[:2])
    if not dry_norm:
        # Track 05 includes notes sent only to the room. Keep their
        # original gain envelope while disabling the direct output.
        bus, direct = len(ROOM)-1, 0
        amplitude = gain[:,2]/ROOM[bus]
    else:
        send = direction[2]*norm[pan]/dry_norm
        if getattr(note, "wide_send", False):
            while send > 1.04 and direct > 1:
                direct -= 1
                amplitude /= 10**(-6/20)
                send *= 10**(-6/20)
        bus = min(range(len(ROOM)), key=lambda i: abs(ROOM[i]-send))
    codes = envelope(amplitude*patch.scale*trim, note.rms[:note.blocks]/patch.scale, floor)
    rate = patch.ratio * int(note.pitch[0])/32768
    (low, s0), (high, s1) = pitch_steps(rate)
    ideal = rate*4096
    f = low if ideal-s0 <= s1-ideal else high
    diff = 0.
    limit = tolerance * patch.ratio*4096/BLOCK
    changes = []
    last = int(note.pitch[0])
    for j, code in enumerate(codes.tolist()):
        if note.pitch[j] != last:
            last = int(note.pitch[j])
            rate = patch.ratio * last / 32768
            (low, s0), (high, s1) = pitch_steps(rate)
            ideal = rate*4096
            f = low if ideal-s0 <= s1-ideal else high
        if diff + (s1 if f == high else s0) - ideal > limit:
            f = low
        elif diff + (s1 if f == high else s0) - ideal < -limit:
            f = high
        diff += (s1 if f == high else s0) - ideal
        if not changes or changes[-1][1:] != (code, f):
            changes.append((j, code, f))
    return (direct << 5) | pan, bus, changes


def encode(notes, patches, image, tags, tolerance, floor, repair=None, *, frames=END,
           compact=False, trim=.89, room_tail_ticks=0):
    buf = bytearray(256)
    buf[:4] = b"Vgm "
    def u32(offset, value):
        struct.pack_into("<I", buf, offset, value)
    u32(0x08, 0x171)
    ticks = round(frames*44100/RATE)
    u32(0x18, ticks)
    u32(0x34, 256-0x34)
    u32(0xB8, RATE*512)
    buf[0x7C] = 64

    # One upload. Clear the delay area as well so restarts do not leak
    # feedback data from the preceding play.
    if compact:
        from scsp_pack import bank_transfer, wait
        buf.extend(bank_transfer(image, patches, DELAY))
    else:
        wait = _wait
        buf.extend(b"\x67\x66\xe0"+struct.pack("<II", 4+DELAY+len(image), 0))
        buf.extend(bytes(DELAY))
        buf.extend(image)
    counts = Counter()
    regs = bytearray(4096)

    def wr(addr, value, force=False):
        value &= 255
        if force or regs[addr] != value:
            regs[addr] = value
            buf.extend(struct.pack(">BHB", 0xC5, addr, value))
            counts[addr % 32 if addr < 0x400 else "dsp"] += 1

    def word(addr, val, force=False):
        wr(addr, val >> 8, force)
        wr(addr+1, val, force)

    dsp = DSP().build(ROOM)
    word(0x400, 15, True)
    word(0x402, 0, True)
    for i, coef in enumerate(dsp.coefs):
        word(0x700+2*i, coef*8)
    for i, tap in enumerate(dsp.taps):
        word(0x780+2*i, tap)
    for i, op in enumerate(dsp.code):
        for j, v in enumerate(op):
            word(0x800+8*i+2*j, v)
    word(0xBF0, 0, True)  # libvgm starts MPRO on a write to BF0
    word(0xBFE, 0, True)
    wr(0x17, 0xE0)
    for slot in range(24):
        wr(slot*32+9, 31)
        wr(slot*32+12, 1)  # SDIR, software envelope via TL

    events = defaultdict(list)
    for n in notes:
        p = patches[n.book]
        if repair:
            pan, bus, edits = slot_controls(n, p, repair.tolerance(n, tolerance), floor, trim)
        else:
            pan, bus, edits = slot_controls(n, p, tolerance, floor)
        if repair:
            controls = repair.schedule(n, p, edits, image)
        else:
            controls = ((block*BLOCK, tl, f) for block, tl, f in edits)
        for offset, tl, f in controls:
            start = (p, pan, bus) if offset == 0 else None
            events[n.start+offset].append((n.slot*32, tl, f, start))
        events[n.start+n.blocks*BLOCK].append((n.slot*32, None, None, None))

    tick = 0
    room_end = ticks - room_tail_ticks
    active = set()
    for frame in sorted(events):
        # libvgm's linear upsampler buffers one chip frame before render.
        # Latch on the tick after floor() for frame-accurate 44.1 kHz output.
        target = frame*44100//RATE + 1
        if tick < room_end <= target:
            wait(buf, room_end-tick)
            wr(0x17, 0)
            tick = room_end
        wait(buf, target-tick)
        tick = target
        release, attack = None, None
        restarting = {base for base, tl, f, start in events[frame] if start}
        for base, tl, f, start in events[frame]:
            if tl is None:
                active.remove(base)
                if compact:
                    # SDIR bypasses the EG after KEYOFF. Mute both sends
                    # with TL, except on an immediate retrigger.
                    if base not in restarting:
                        wr(base+13, 255)
                    if release is not None:
                        wr(release, 0, True)
                else:
                    wr(base, 0, True)
                    wr(base+0x15, 0)
                    wr(base+0x16, 0)
                release = base
        if release is not None:
            wr(release if compact else 31*32, 0x10, True)
        for base, tl, f, start in events[frame]:
            if tl is None:
                continue
            if start:
                if base in active:
                    raise ValueError("Overlapping slot assignment")
                active.add(base)
                p, pan, bus = start
                word(base+2, p.start)
                word(base+4, p.loop)
                word(base+6, p.length if p.loop else p.length+1)
                wr(base+0x15, (bus << 3) | 7)
                wr(base+0x16, pan)
                wr(base+1, (p.start >> 16) | (0 if p.pcm16 else 0x10) | (32 if p.loop else 0))
                if compact:
                    if attack is not None:
                        wr(attack, 8, True)
                else:
                    wr(base, 8, True)
                attack = base
            wr(base+13, tl)
            word(base+16, f)
        if attack is not None:
            wr(attack if compact else 31*32, 0x18 if compact else 0x10, True)
    if active or tick > ticks:
        raise ValueError("Bad note end")
    if tick < room_end:
        wait(buf, room_end-tick)
        wr(0x17, 0)
        tick = room_end
    wait(buf, ticks-tick)
    buf.append(0x66)
    u32(0x14, len(buf)-0x14)
    fields = [tags["title"], "", tags["game"], "", "Nintendo 64", "",
              tags["artist"], "", tags["year"], tags.get("ripper", ""),
              "YMF292 / SCSP. Static instrument bank and live DSP reverb."]
    gd3 = ("\0".join(fields)+"\0").encode("utf-16le")
    buf.extend(struct.pack("<4sII", b"Gd3 ", 0x100, len(gd3))+gd3)
    u32(4, len(buf)-4)
    print("DSP", len(dsp.code), "TL", counts[13], "pitch", counts[16]+counts[17],
          "total register writes", sum(counts.values()))
    return bytes(buf)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--rebuild", action="store_true")
    parser.add_argument("--bank-kib", type=int, default=496, choices=range(200, 497), metavar="200..496")
    parser.add_argument("--tolerance", type=float, default=.095)
    parser.add_argument("--floor", type=float, default=4.)
    parser.add_argument("--mini", action="store_true", help="compact bank with protected solos and click control")
    args = parser.parse_args()
    notes, bank, tags = load_song(rebuild=args.rebuild)
    repair = None
    if args.mini:
        from ob64_mini import Mini, pack
        repair = Mini()
        tags["ripper"] = "Denjhang"
        args.bank_kib, args.tolerance, args.floor = 256, .2, 10.
    patches, image = make_bank(notes, bank, args.bank_kib*1024, repair)
    print("Notes", len(notes), "instruments", len(patches), "bank", len(image), flush=True)
    log = encode(notes, patches, image, tags, args.tolerance, args.floor, repair,
                 compact=args.mini)
    if repair:
        repair.report()
    packed = gzip.compress(log, compresslevel=9, mtime=0)
    if repair:
        packed = pack(log, packed)
    args.out.mkdir(exist_ok=True, parents=True)
    (args.out / "SCSP.vgm").write_bytes(log)
    (args.out / "SCSP.vgz").write_bytes(packed)
    print("VGM", len(log), "VGZ", len(packed))


if __name__ == "__main__":
    main()
