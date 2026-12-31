"""Capture the supplied Japanese Ogre Battle 64 set, retaining note events."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import struct
import subprocess

import numpy as np

from ob64 import PROBE, RATE, ROOT, LIB_SHA

CACHE = PROBE / "ogre-set"
TRACKS = CACHE / "usf"
LIB = "NUS-NOBJ-JPN.usflib"
EVENT_BYTES = 32 * 4  # ob64_log.c writes 32 little-endian uint32 fields per row.


def valid_cache(path):
    if not path.is_file():
        return False
    size = path.stat().st_size
    return size > 0 and size % EVENT_BYTES == 0


def seconds(tag):
    return sum(float(x)*60**i for i, x in enumerate(reversed(tag.split(":"))))


def load_member(file):
    b = file.read_bytes()
    length = struct.unpack_from("<I", b, 4)[0]
    if b[:4] != b"PSF!" or any(b[8:12]) or 16+length > len(b):
        raise ValueError(f"Bad USF section in {file}")
    tags = dict(line.split("=", 1) for line in b[16+length:].removeprefix(b"[TAG]").decode().splitlines() if "=" in line)
    return b[4:8]+b[16:16+length], tags


def capture(jobs):
    archive, = (ROOT / "local/roms/N64").glob("Ogre Battle 64*.7z")
    TRACKS.mkdir(exist_ok=True, parents=True)
    subprocess.run(["tar", "-xf", archive, "-C", TRACKS], check=True)
    if hashlib.sha256((TRACKS / LIB).read_bytes()).hexdigest() != LIB_SHA:
        raise ValueError("Unexpected USF library")
    library, _ = load_member(TRACKS / LIB)
    lib = PROBE / "lazyusf2"
    exe = CACHE / "trace.exe"
    subprocess.run(["gcc", "-std=c11", "-O2", "-Wall", "-I", lib,
                    Path(__file__).with_name("ob64_log.c"), lib / "liblazyusf.a",
                    "-Wl,--wrap=alist_process", "-static", "-lz", "-lm", "-o", exe], check=True)
    songs = {}
    for path in sorted(TRACKS.glob("*.miniusf")):
        _, tags = load_member(path)
        key = path.name[:2]
        if tags["_lib"] != LIB or key in songs:
            raise ValueError(path)
        tags.update(name=path.stem, frames=round(RATE*(seconds(tags["length"])+seconds(tags.get("fade","0")))))
        songs[key] = tags
    (CACHE / "songs.json").write_text(json.dumps(songs, indent=2), encoding="utf8")

    def run(key):
        song = songs[key]
        events = CACHE / (key+".bin")
        if valid_cache(events):
            return
        temp = events.with_suffix(".tmp")
        payload = library+load_member(TRACKS / (song["name"]+".miniusf"))[0]
        proc = subprocess.run([exe, str(song["frames"]), temp], input=payload,
                              stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        if proc.returncode or not valid_cache(temp):
            reason = proc.stderr[-400:].decode("utf8", errors="replace")
            raise RuntimeError(f"Track {key}: invalid capture (exit {proc.returncode}): {reason}")
        a = np.memmap(temp, dtype="<i4", mode="r").reshape(-1, 32)
        print(key, len(a), len(np.unique(a[:,1])), len(np.unique(a[:,2])),
              "starts", int(sum(a[:,4] & 1)), flush=True)
        del a
        temp.replace(events)
    with ThreadPoolExecutor(jobs) as pool:
        list(pool.map(run, sorted(songs, key=lambda k: (k not in ["01","02","42","61","91"], k))))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jobs", type=int, default=4)
    capture(parser.parse_args().jobs)
