"""Extract the supplied Overture's RSP notes and their reusable sample bank."""
from dataclasses import dataclass
import json
from pathlib import Path
import subprocess

import numpy as np

from ob64 import LATENCY, PROBE, RATE, ROOT, WORK, load_input, unpack

BLOCK = 184
ATTACK_PAD = 3  # The original four-tap resampler starts three samples back.


@dataclass
class Sample:
    pcm: np.ndarray
    loop: int | None


@dataclass
class Note:
    start: int
    book: int
    pitch: np.ndarray
    gain: np.ndarray
    rms: np.ndarray
    slot: int

    @property
    def end(self):
        return self.start + BLOCK * len(self.pitch)


def trace(archive):
    from ob64_bank import memory, instrument

    payload, _ = load_input(archive)
    WORK.mkdir(exist_ok=True, parents=True)
    lib = PROBE / "lazyusf2"
    exe = WORK / "trace.exe"
    subprocess.run(["gcc", "-std=c11", "-O2", "-Wall", "-I", lib,
                    Path(__file__).with_name("ob64_log.c"), lib / "liblazyusf.a",
                    "-Wl,--wrap=alist_process", "-static", "-lz", "-lm", "-o", exe], check=True)
    events = WORK / "events.bin"
    raw = subprocess.check_output([exe, str(66 * RATE), events], input=payload)
    bus, _ = unpack(raw, 66 * RATE)
    np.save(WORK / "buses.npy", bus)
    bankdir = PROBE / "compact-bank"
    bankdir.mkdir(exist_ok=True)
    ram = memory(archive)
    bank = {}
    for book in np.unique(np.fromfile(events, "<i4").reshape(-1, 32)[:, 2]).tolist():
        info, pcm = instrument(*ram, book)
        (bankdir / info["file"]).write_bytes(pcm)
        bank[str(book)] = info
    (bankdir / "bank.json").write_text(json.dumps(bank, indent=2), encoding="utf-8")


def load_song(rebuild=False):
    archive = next((ROOT / "local/roms/N64").glob("Ogre Battle 64*.7z"))
    _, tags = load_input(archive)
    bankdir = PROBE / "compact-bank"
    if rebuild or not (WORK / "events.bin").exists() or not (bankdir / "bank.json").exists():
        trace(archive)
    waves = json.loads((bankdir / "bank.json").read_text("utf-8"))
    bank = {}
    for key, info in waves.items():
        pcm = np.fromfile(bankdir / info["file"], "<i2")
        loop = info["loop_start"]
        if loop is not None:
            pcm = pcm[:info["loop_end"]]
            loop += ATTACK_PAD
        bank[int(key)] = Sample(np.pad(pcm, (ATTACK_PAD, 0)), loop)
    rows = np.fromfile(WORK / "events.bin", "<i4").reshape(-1, 32)
    rows = rows[np.lexsort((rows[:, 0], rows[:, 1]))]
    if not np.array_equal((rows[:, 5] + 2*BLOCK*rows[:, 3]) % 65536, rows[:, 15]):
        raise ValueError("Resampler phase mismatch")
    notes = []
    slots = {state: i for i, state in enumerate(np.unique(rows[:, 1]))}
    for a in np.split(rows, np.flatnonzero(rows[:, 4] & 1)[1:]):
        start = int(a[0, 0])*BLOCK + LATENCY
        book = int(a[0, 2])
        if (not a[0, 4] or np.any(np.diff(a[:, 0]) != 1) or np.any(a[:, 2] != book)
                or np.any(a[:, 1] != a[0, 1]) or not np.array_equal(a[:-1, 15], a[1:, 5])):
            raise ValueError("Bad note boundary")
        wave = bank[book]
        pitch = a[:, 3].astype(np.int64)
        pos = ((np.cumsum(pitch) - pitch) * BLOCK // 32768) + ATTACK_PAD
        if wave.loop is not None:
            wrap = pos >= len(wave.pcm)
            pos[wrap] = wave.loop + (pos[wrap]-wave.loop) % (len(wave.pcm)-wave.loop)
        # One loop transition in this capture differs by 37 PCM units.
        error = a[:, 16].astype(np.int16).astype(int) - wave.pcm[pos]
        if np.count_nonzero(error) > 1 or np.max(np.abs(error)) > 37:
            raise ValueError(f"Wave start mismatch at {start} for {book}")
        # Midpoint of each 184-frame n_audio linear volume ramp.
        lr = (a[:, 8:10].astype(float) + a[:, 10:12]) / (2.0 * 65536 * 32768)
        dry = lr * (a[:, 13:14] / 32768)
        wet = lr.sum(axis=1) * a[:, 12] * (23170 / 32768**2)
        notes.append(Note(start, book, pitch, np.column_stack((dry, wet)),
                          np.sqrt(a[:, 14]), slots[a[0, 1]]))
    return sorted(notes, key=lambda n: n.start), bank, tags
