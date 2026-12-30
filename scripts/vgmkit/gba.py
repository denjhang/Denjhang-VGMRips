"""Export the supported Swordcraft Story GSF sets to instrument-based VGZ."""

import gzip
import io
import json
import math
import struct
import subprocess
import tempfile
import wave as wav
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from importlib.util import find_spec
from pathlib import Path

from gba_psg import GbaPsg
from gba_sappy import FPS, duration, library, read_song, ticks, trace, wave
from ymz280 import YmzWriter


def _same_attacks(data, first, period):
    # A fast tempo can skip a tick entirely between two frame snapshots.
    # In that case verify the sample starts and PSG trigger writes separately.
    starts = defaultdict(set)
    for t, _, address, *_ in data["pcm"]:
        if address > 0:
            starts[t].add(address)
    for t, addr, size, value in data["psg"]:
        for i in range(size):
            reg = addr + i - 0x04000000
            if reg in (0x65, 0x6D, 0x75, 0x7D) and value >> (8 * i) & 0x80:
                starts[t].add(reg)
    end = len(data["positions"])
    for shift in (period, -period):
        same = total = 0
        for t, keys in starts.items():
            if first <= t < end and first <= t + shift < end:
                near = set().union(*(starts.get(t + shift + j, ()) for j in range(-2, 3)))
                same += len(keys & near)
                total += len(keys)
        if total < 24 or same < total * 0.95:
            return False
    return True


def loop_frames(data, *, length_tolerance=300):
    """Find a repeated sequence across all tracks. Allow two VBlanks of jitter.

    The sets use approximate two-pass length tags. Use those as a sanity
    check, never as the source of the loop point. Prefer a seam with the
    same sample, pitch and level on each physical channel.
    """
    states = data["positions"]
    n = len(states)
    past, distances = {}, Counter()
    for i, state in enumerate(states):
        if state and state in past and i - past[state] > 120:
            distances[i - past[state]] += 1
        past[state] = i
    if not distances or not states[-1]:
        return None, n
    period, _ = distances.most_common(1)[0]
    if sum(distances[period + d] for d in (-1, 0, 1)) < period // 5:
        return None, n
    first = next((i for i in range(n - period)
                  if states[i] and states[i] == states[i + period]), None)
    if first is None or abs(first + period * 2 - n) > length_tolerance:
        return None, n
    matches = sum(s != 0 and s in states[j-2:j+3]
                  for j, s in enumerate(states[first:n-period], first+period))
    if matches < (n - period - first) * 0.85 and not _same_attacks(data, first, period):
        return None, n
    candidates = [i for i in range(first, min(first + 180, n - period - 1))
                  if states[i] == states[i + period]]
    if not candidates:
        return None, n
    wanted = set(candidates) | {i + period for i in candidates}
    voices = [None] * data["channels"]
    snapshots = {}
    events = iter(data["pcm"])
    event = next(events, None)
    for i in sorted(wanted):
        while event and event[0] <= i:
            _, ch, addr, step, left, right = event
            if addr == -1:
                addr = voices[ch][0]
            voices[ch] = (addr, step, left, right) if addr else None
            event = next(events, None)
        snapshots[i] = tuple(voices)

    def difference(i):
        a, b = snapshots[i], snapshots[i + period]
        return sum(1 for x, y in zip(a, b) if x != y)

    start = min(candidates, key=difference) + 1
    return start, start + period


def _clock(rates):
    # Keep the chip's internal render rate >= 44100 Hz. Tune a single
    # clock for this song so low notes do not all inherit a 172 Hz step.
    if not rates:
        return 16_934_400
    minimum = max(8_467_200, math.ceil(max(rates) * 192))
    common = rates.most_common(64)

    def error(clock):
        unit = clock / (384 * 256)
        return sum(weight * ((round(rate / unit) * unit - rate) / rate) ** 2
                   for rate, weight in common)
    return min(range(minimum, min(minimum + 2_000_000, 16_934_400) + 1, 4096),
               key=error, default=minimum)


def _pcm_events(rom, data, end, bank):
    # MP2K clears status *after* processing a block. For a one-shot that
    # runs out within this block, let YMZ play its tail to the exclusive
    # stop address. Moving that key-off to the next boundary preserves up
    # to one VBlank of a drum hit. Earlier releases still stop immediately.
    block = round(data["rate"] / FPS)
    remaining = {}
    events = []
    for t, ch, addr, step, left, right in data["pcm"]:
        if t >= end:
            break
        if addr > 0:
            if addr not in bank:
                bank[addr] = wave(rom, addr)
            pcm, repeat, _ = bank[addr]
            if repeat is None:
                remaining[ch] = (t, step, len(pcm) << 23)
            else:
                remaining.pop(ch, None)
        elif ch in remaining:
            last, inc, count = remaining.pop(ch)
            count -= (t - last) * inc * block
            if addr == -1:
                remaining[ch] = (t, step, count)
            elif 0 < count <= inc * block:
                t += 1
        if t < end:
            events.append((t, ch, addr, step, left, right))
    return sorted(events, key=lambda event: event[0])


def encode(rom, data, tags, *, bounds=None, clock=None):
    first, end = loop_frames(data) if bounds is None else bounds
    rate = data["rate"] / (1 << 23)
    rates = Counter(step * rate for t, _, addr, step, _, _ in data["pcm"]
                    if addr and t < end)
    writer = YmzWriter(_clock(rates) if clock is None else clock)
    psg = GbaPsg(writer)
    bank = {}
    keys = 0
    counts = Counter()
    # PSG MMIO stores precede the PCM mixer within a single VBlank.
    stores = iter(data["psg"])
    store = next(stores, None)
    for frame, ch, addr, step, left, right in _pcm_events(rom, data, end, bank):
        while store and store[0] <= frame:
            psg.write(ticks(store[0]), *store[1:])
            store = next(stores, None)
        t = ticks(frame)
        if not addr:
            writer.note_off(t, ch)
            continue
        params = step * rate, left / 255, right / 255
        if addr > 0:
            pcm, repeat, _ = bank[addr]
            writer.note_on(t, ch, pcm, repeat, *params)
            keys += 1
            counts[addr] += 1
        else:
            writer.update(t, ch, *params)
    while store and store[0] < end:
        psg.write(ticks(store[0]), *store[1:])
        store = next(stores, None)
    if not (keys or psg.triggers):
        raise ValueError("No playable voice events")
    loop = ticks(first) if first is not None else None
    # libvgm applies 12 dB less gain to YMZ when the DMG core is present.
    # Compensate in the header, leaving the full PCM8 instrument bytes intact.
    gain = (4.5 if psg.triggers else -7.5) if keys else -1.5
    notes = "GBA MP2K voice conversion. " + (
        "Original PCM8 instruments on YMZ280B." if keys else "PSG only.")
    raw = writer.finish(ticks(end), loop, tags.get("title", ""), tags["game"],
                        artist=tags.get("artist", ""), date=tags.get("year", ""),
                        notes=notes, gain_db=gain)
    report = dict(title=tags.get("title"), ticks=ticks(end), loop_at=loop,
                  ymz_chips=writer.chip_count, pcm_channels=data["channels"],
                  peak_pcm=data["peak"], pcm_key_ons=keys, psg_triggers=psg.channel_triggers,
                  samples=writer.sample_count, rom_bytes=writer.rom_bytes, gain_db=gain,
                  ymz_clock=writer.clock if keys else None,
                  max_pitch_error_cents=round(writer.max_pitch_error_cents, 2),
                  clipped_rates=writer.clipped_rates, reverb=data["reverb"],
                  warnings=sorted(psg.warnings),
                  wave_uses={f"{addr:08X}": n for addr, n in sorted(counts.items())})
    return gzip.compress(raw, compresslevel=9, mtime=0), report


def write_bank(rom, folder, reports):
    """Export each referenced GBA WaveData once, with its original loop metadata."""
    folder.mkdir(exist_ok=True)
    samples = {}
    for address in sorted({addr for r in reports for addr in r["wave_uses"]}):
        pcm, loop, rate = wave(rom, int(address, 16))
        buffer = io.BytesIO()
        with wav.open(buffer, "wb") as out:
            out.setparams((1, 1, max(1, round(rate)), len(pcm), "NONE", ""))
            out.writeframes(pcm.translate(bytes(i ^ 128 for i in range(256))))
        raw = bytearray(buffer.getvalue())
        if len(raw) & 1:
            raw.append(0)
        if loop is not None:
            # RIFF smpl uses an inclusive end and zero play count for infinity.
            raw.extend(struct.pack("<4s16I", b"smpl", 60, 0, 0, round(1e9 / rate), 60,
                                   0, 0, 0, 1, 0, 0, 0, loop, len(pcm) - 1, 0, 0))
        struct.pack_into("<I", raw, 4, len(raw) - 8)
        (folder / (address + ".wav")).write_bytes(raw)
        samples[address] = dict(length=len(pcm), loop_start=loop, rate=rate)
    save_json(folder / "samples.json", samples)


def save_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


_load = lru_cache(maxsize=1)(library)


def convert(job):
    lib, mini, folder = job
    driver, rom = _load(lib)
    song, tags = read_song(mini, driver, lib.name)
    data = trace(driver, rom, song, duration(tags))
    return export(mini, folder, rom, song, tags, data)


def export(mini, folder, rom, song, tags, data):
    vgz, report = encode(rom, data, tags)
    name = mini.stem + ".vgz"
    (folder / name).write_bytes(vgz)
    return dict(file=name, song=song, vgz_bytes=len(vgz), **report)


def index(folder, rom, reports):
    playlist = "".join(row["file"] + "\n" for row in reports)
    (folder / "playlist.m3u").write_text(playlist, encoding="utf-8")
    save_json(folder / "tracks.json", reports)
    write_bank(rom, folder / "Samples", reports)


def convert_set(source, output, jobs=1, track=None):
    libs = list(source.glob("*.gsflib"))
    files = sorted(source.glob("*.minigsf"))
    if len(libs) != 1 or not files:
        raise ValueError(f"Expected one .gsflib and matching miniGSFs in {source}")
    lib = libs[0]
    driver, rom = _load(lib)
    if track is not None:
        files = [f for f in files if int(f.name.split()[0]) == track]
        if not files:
            raise ValueError(f"No playlist number {track} in {source}")
    folder = output / driver.code
    folder.mkdir(parents=True, exist_ok=False)
    tasks = [(lib, f, folder) for f in files]
    if jobs > 1 and len(tasks) > 1:
        with ProcessPoolExecutor(jobs) as pool:
            reports = list(pool.map(convert, tasks))
    else:
        reports = [convert(j) for j in tasks]
    index(folder, rom, reports)
    print(f"{driver.code}: {len(reports)} VGZ, {sum(bool(r['loop_at']) for r in reports)} loops")


def run(source, output, jobs, track):
    if find_spec("unicorn") is None:
        raise ValueError("GBA conversion requires the unicorn package (tested with 2.1.4)")
    if not 1 <= jobs <= 32:
        raise ValueError("--jobs must be between 1 and 32")
    if source.is_dir() and list(source.glob("*.gsflib")):
        return convert_set(source, output, jobs, track)
    archives = sorted(source.glob("*.7z")) if source.is_dir() else [source]
    if not archives:
        raise ValueError("Expected Swordcraft Story GSF sets (.7z or extracted)")
    for path in archives:
        if path.suffix.lower() != ".7z":
            raise ValueError("Expected a .7z file")
        with tempfile.TemporaryDirectory() as tmp:
            try:
                subprocess.run(["tar", "-xf", str(path.resolve()), "-C", tmp,
                                "*.gsflib", "*.minigsf"], check=True)
            except (OSError, subprocess.CalledProcessError) as exc:
                raise ValueError(f"Cannot unpack {path} with tar. Supply an extracted GSF folder.") from exc
            convert_set(Path(tmp), output, jobs, track)
