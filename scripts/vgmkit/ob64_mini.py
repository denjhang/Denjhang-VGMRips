"""Small SCSP bank with protected exposed instruments and phase-aware TL changes."""
from collections import Counter
import gzip
import math
from pathlib import Path
import subprocess
import tempfile

import numpy as np

from ob64_events import BLOCK

# The three exposed woodwind samples in the last passage have harmonics
# that produce audible interpolation images at the unrestricted Mini rates.
SOLO_RATES = {0x167260: .91, 0x167400: .86, 0x1674d0: .83}
# Additional instruments whose strongest image is above -60 dBFS in
# the original Mini. Keep the original allocation for all other waves.
FLOORS = {**SOLO_RATES, 0x168550: .50, 0x168fe0: .32, 0x168d70: .29,
          0x168ca0: .28, 0x169320: .33, 0x164e20: .76, 0x164d50: .47,
          0x1679b0: .45}


class Mini:
    def __init__(self):
        self.one_shot = {}
        self.stats = []
        self.tl = np.array([sum(d for i, d in enumerate((.4, .8, 1.5, 3, 6, 12, 24, 48))
                                if v >> i & 1) for v in range(256)])
        self.level = 10**(-self.tl/20)

    def protect(self, notes, bank, stop, ratios):
        counts = Counter(n.book for n in notes)
        for book, minimum in FLOORS.items():
            if book not in bank:
                continue
            period = len(bank[book].pcm) - (bank[book].loop or 0) if len(bank[book].pcm) == stop[book] else stop[book]
            natural = ratios[book]
            if natural >= minimum:
                continue
            # Pick integer loop periods whose step registers closely match
            # the most frequently played pitches, with no loss elsewhere.
            choices = np.arange(math.ceil(minimum*period), math.ceil((minimum+.03)*period))/period
            score = np.zeros(len(choices))
            for n in notes:
                if n.book != book:
                    continue
                step = choices*(int(n.pitch[0])/8.)
                unit = np.maximum(1., 2.**(np.floor(np.log2(step))-10))
                score += np.abs(step-np.rint(step/unit)*unit)*math.sqrt(n.power)
            ratios[book] = float(choices[np.argmin(score)])
        # Single-use non-looping notes can keep their continuous original
        # gain curve inside their individual sample. In particular, the very
        # low 0x165310 has less than one zero crossing per envelope block.
        for n in notes:
            if counts[n.book] == 1 and bank[n.book].loop is None and np.all(n.pitch == n.pitch[0]):
                self.one_shot[n.book] = n
                ratios[n.book] = 1.

    @staticmethod
    def tolerance(note, default):
        return .048 if note.book in SOLO_RATES else default

    def wave(self, book, data, scale, ratio, loop, pcm):
        if book not in self.one_shot:
            return b"\0"+data[1:], scale, False
        assert not loop and ratio == 1. and len(pcm) == len(data)
        n = self.one_shot[book]
        level = np.linalg.norm(n.gain[:n.blocks, :2], axis=1)
        gain = level/level.max()
        t = np.arange(len(pcm))*32768/int(n.pitch[0])
        times = np.r_[0, (np.arange(n.blocks)+.5)*BLOCK, n.blocks*BLOCK]
        amp = np.interp(t, times, np.r_[0, gain, 0])
        # Preserve pitch, pan and live DSP send. Only this instrument's own
        # scalar level is included. The final mix never enters the bank.
        n.gain[:n.blocks] = n.gain[np.argmax(level)]
        fitted = np.rint(pcm*amp).astype(">i2")
        return fitted.tobytes(), 1., True

    def schedule(self, n, p, edits, image):
        from ob64_scsp import DELAY
        e = np.array(edits, dtype=np.int64)
        block, tl, fns = e.T
        # Use the same fixed-point address accumulator as the local SCSP core.
        octave = ((fns >> 11)^8)-8
        step = ((fns & 1023)+1024)*np.exp2(octave+2)
        inc = np.repeat(step.astype(np.int64), np.diff(np.r_[block, n.blocks]))
        pos = np.r_[0, np.cumsum(inc*BLOCK)]
        wave = np.frombuffer(image, dtype=">i2" if p.pcm16 else "i1",
                             offset=p.start-DELAY, count=p.length).astype(np.int64)
        if not p.pcm16:
            wave *= 256

        def at(t):
            phase = pos[t//BLOCK]+inc[t//BLOCK]*(t % BLOCK)
            i = phase >> 12
            frac = phase & 4095

            def x(j):
                if p.loop:
                    j = np.where(j >= p.length, p.loop+(j-p.loop)%(p.length-p.loop), j)
                elif np.any(j >= p.length):
                    # Non-looping slots stop at LEA, including their zero guard.
                    return np.where(j < p.length, wave[np.minimum(j, p.length-1)], 0)
                return wave[j]
            return (x(i)*(4096-frac)+x(i+1)*frac) >> 12

        # Keep pitch changes on the original timeline. Move TL to a low
        # amplitude sample without crossing the neighbouring TL writes.
        duration = n.blocks*BLOCK
        pitch = {int(block[i])*BLOCK: int(fns[i]) for i in np.flatnonzero(np.r_[True, np.diff(fns)!=0])}
        levels = {0: int(tl[0])}
        idx = np.flatnonzero(np.diff(tl) != 0)
        centers = block[idx+1]*BLOCK
        deltas = np.abs(np.diff(self.level[tl])[idx])
        offsets = np.arange(-91, 92)
        candidates = centers[:, None]+offsets
        magnitude = abs(at(candidates))*deltas[:, None]
        # Prefer the original block boundary for inaudible changes, else
        # move to a nearby point where the gain step has minimal amplitude.
        # Prefer coincident command times, particularly during chord attacks.
        # Fall back to the precise sample on large gain changes.
        scores = magnitude + np.abs(offsets)*.035 + 3*(offsets%8 != 0)
        choice = np.argmin(scores, axis=1)
        choice[magnitude[:, 91] < 10.] = 91
        times = centers + offsets[choice]
        steps = magnitude[np.arange(len(choice)), choice].copy()
        for j in np.flatnonzero(steps > 10.):
            first = max(1 if not j else times[j-1]+1, centers[j]-BLOCK+1)
            last = min(duration-1 if j+1 == len(times) else times[j+1], centers[j]+BLOCK)
            span = np.arange(first, last)
            jump = np.abs(at(span))*deltas[j]
            best = int(np.argmin(jump+np.abs(span-centers[j])*.012))
            times[j], steps[j] = span[best], jump[best]
        levels.update(zip(times.tolist(), tl[idx+1].tolist()))
        # Check the final two blocks, including any last TL change. Some
        # stolen voices have no usable zero crossing after the final change.
        stop = np.arange(max(1, duration-2*BLOCK), duration)
        tl_at_stop = np.r_[tl[0], tl[idx+1]][np.searchsorted(times, stop, side="left")]
        tail = np.abs(at(stop))*self.level[tl_at_stop]
        before = float(abs(at(duration-1))*self.level[tl[-1]])
        if before > 8.:
            sel = int(np.argmin(tail+(duration-stop)*.025))
            t = int(stop[sel])
            levels = {k:v for k,v in levels.items() if k<t}
            levels[t] = 255
        # If a single jump remains large, split it over the quietest points
        # that surround it. This adds writes only for outliers.
        keys = sorted(levels)
        jumps = abs(at(np.array(keys[1:], dtype=int))*np.diff(self.level[[levels[k] for k in keys]]))
        for j in np.flatnonzero(jumps > 12)+1:
            t = keys[j]
            prev = max(k for k in levels if k<t)
            old, new = levels[prev], levels[t]
            lo = max(prev+1, t-90)
            hi = min(t+91, keys[j+1] if j+1<len(keys) else duration)
            candidates = np.arange(lo, hi)
            values = abs(at(candidates)).astype(float)
            # Partition the linear level difference inversely to the
            # waveform amplitude at a few candidate sample boundaries.
            seq = np.sort(np.argsort(values)[:min(10, abs(new-old))])
            weights = 1./np.maximum(1, values[seq])
            fraction = np.cumsum(weights)/np.sum(weights)
            targets = self.level[old] + fraction*(self.level[new]-self.level[old])
            ramp = np.searchsorted(-(self.level[1:]+self.level[:-1])*.5, -targets)
            peak = max(values[seq]*abs(np.diff(self.level[np.r_[old,ramp]])))
            if peak < jumps[j-1]:
                del levels[t]
                levels.update(zip(candidates[seq].tolist(), ramp.tolist()))
        keys = sorted(levels)
        values = self.level[[levels[k] for k in keys]]
        steps = abs(at(np.array(keys[1:], dtype=int))*np.diff(values))
        # Very low notes can have no zero crossing within 90 samples.
        # Move only remaining outliers within the neighbouring TL interval.
        for i in np.flatnonzero(steps > 24.) + 1:
            t = keys[i]
            span = np.arange(max(keys[i-1]+1, t-2*BLOCK),
                             min(keys[i+1] if i+1<len(keys) else duration, t+2*BLOCK+1))
            jumps = abs(at(span)*(values[i]-values[i-1]))
            best = int(np.argmin(jumps+abs(span-t)*.005))
            if jumps[best] < steps[i-1]:
                keys[i] = int(span[best])
                levels[keys[i]] = levels.pop(t)
                steps[i-1] = jumps[best]
        if np.any(steps > 24.):
            # A ramp split into several writes can trap a difficult step
            # between two other writes. Refit a small neighbourhood with
            # the chip's actual quantized TL levels. Prefer quiet crossings
            # and never change the attack or the final level.
            for _ in range(12):
                i = int(np.argmax(steps))+1
                if steps[i-1] <= 24.:
                    break
                t = keys[i]
                for radius in (32, 90, 184, 368, 552):
                    lo = max(1, t-radius)
                    hi = min(duration, t+radius+1)
                    left, right = np.searchsorted(keys, [lo,hi])
                    old = levels[keys[left-1]]
                    new = levels[keys[right-1]]
                    span = np.arange(lo,hi)
                    amp = abs(at(span))
                    # Test a small number of the least audible instants
                    # first, then all of them for low-frequency material.
                    order = np.argsort(amp+.05*abs(span-t))
                    for count in (1, 4, 16, len(span)):
                        inserts = {}
                        code = old
                        for idx in sorted(order[:count]):
                            if code == new:
                                break
                            bound = 23.9/max(1,int(amp[idx]))
                            if code < new:
                                v = min(new, np.searchsorted(-self.level, bound-self.level[code], "right")-1)
                            else:
                                v = max(new, np.searchsorted(-self.level, -bound-self.level[code]))
                            if code != v:
                                inserts[int(span[idx])] = int(v)
                                code = v
                        if code == new:
                            break
                    if code == new:
                        for key in keys[left:right]:
                            del levels[key]
                        levels.update(inserts)
                        break
                else:
                    break
                keys = sorted(levels)
                values = self.level[[levels[k] for k in keys]]
                steps = abs(at(np.array(keys[1:],dtype=int))*np.diff(values))
                if not len(steps):
                    break
        worst = float(np.max(steps, initial=0))
        after = float(abs(at(duration-1))*values[-1])
        self.stats.append((n.start, n.book, n.slot, float(np.max(magnitude[:,91], initial=0)),
                           worst, before, after))
        for t in sorted(pitch.keys() | levels.keys()):
            if t in pitch:
                current_f = pitch[t]
            if t in levels:
                current_tl = levels[t]
            yield t, current_tl, current_f

    def report(self):
        a = np.array(self.stats)
        print("Audited notes", len(a), "TL and release step maxima before/after", a[:,3:].max(axis=0))
        print("95th percentile", np.percentile(a[:,3:],95,axis=0))
        if len(a) != 1249 or a[:,4].max() > 24 or a[:,6].max() > 8:
            raise ValueError("Unexpected note count or gain step in Overture")


def pack(log, fallback):
    """Use the local high-compression DEFLATE encoder when available."""
    exe = Path("C:/Program Files/7-Zip/7z.exe")
    if not exe.exists():
        return fallback
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        (folder/"SCSP.vgm").write_bytes(log)
        subprocess.run([exe, "a", "-tgzip", "-mx=9", "-mfb=258", "-mpass=15",
                        "-mtc=off", "packed.vgz", "SCSP.vgm"], cwd=folder,
                       stdout=subprocess.DEVNULL, check=True)
        data = (folder/"packed.vgz").read_bytes()
    # The gzip encoder stores the temporary VGM's modification time.
    data = data[:4] + bytes(4) + data[8:]
    if gzip.decompress(data) != log:
        raise ValueError("Packed file verification failed")
    return min(data, fallback, key=len)
