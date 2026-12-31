"""Compare XMPlay's SCSP input plugin after seeks with uninterrupted playback.

Builds the bundled x86 Winamp host and uses an isolated DLL/INI per run.
Set VGMKIT_XMPLAY_PLUGINS and VGMKIT_CSC to override the Windows defaults.
An optional reference folder enables the multi-rate libvgm comparison.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
import hashlib
import json
from pathlib import Path
import re
import shutil
import struct
import subprocess
from tempfile import TemporaryDirectory
import wave

import numpy as np

from n64_check import PLUGINS, PROBE, build_host
from rr64_scsp import WORK, render


def capture(folder, exe, *options):
    run = subprocess.run([exe, "--wav", *options], cwd=folder, capture_output=True, timeout=360)
    log = run.stdout.decode("ascii", "replace")
    if run.returncode or "EOF=True" not in log or "fullScaleSamples=0" not in log:
        raise ValueError((run.returncode, log[-800:]))
    with wave.open(str(folder/"output.wav"), "rb") as wav:
        if (wav.getframerate(), wav.getsampwidth(), wav.getnchannels()) != (44100, 2, 2):
            raise ValueError("Unexpected host format")
        pcm = np.frombuffer(wav.readframes(wav.getnframes()), "<i2").reshape(-1, 2)
    (folder/"output.wav").unlink()
    return pcm, [(int(ms), int(pos)) for ms,pos in re.findall(r"FLUSH (\d+) (\d+)", log)]


def check(path, dll, host, root, reference):
    packed = path.read_bytes()
    raw = gzip.decompress(packed)
    if raw != path.with_suffix(".vgm").read_bytes():
        raise ValueError(f"VGZ differs from VGM: {path}")
    ticks = struct.unpack_from("<I", raw, 0x18)[0]
    ms = ticks*1000//44100
    # Include the loop vicinity, backwards, time zero and near the fade.
    targets = [min(30000, ms//3), ms*7//10, ms//4, ms//2, 0, ms*9//20, ms//8, ms-1600]
    targets = [10*(v//10) for v in targets]
    with TemporaryDirectory(dir=root) as d:
        f = Path(d)
        shutil.copyfile(dll, f/"in_vgm.dll")
        shutil.copyfile(PLUGINS/"in_vgm.ini", f/"in_vgm.ini")
        (f/"test.vgm").write_bytes(packed)
        (f/"seek.txt").write_text("".join(str(v)+"\n" for v in targets), encoding="ascii")
        linear, _ = capture(f, host)
        jumps, offsets = capture(f, host, "--seek")
    if [t for t,_ in offsets] != targets or len(linear) < ticks:
        raise ValueError((path, offsets, len(linear)))
    if not np.array_equal(linear[:offsets[0][1]], jumps[:offsets[0][1]]):
        raise ValueError(f"Initial playback failed {path}")
    checked = 0
    for j, (time, idx) in enumerate(offsets):
        start = time * 44100//1000
        stop = offsets[j+1][1] if j+1 < len(offsets) else len(jumps)
        size = min(stop-idx, ticks-start)
        if size < 44000 or not np.array_equal(linear[start:start+size], jumps[idx:idx+size]):
            raise ValueError(f"Seek mismatch {path} at {time} ms, {size} frames")
        checked += size
    result = dict(file=path.name, sha256=hashlib.sha256(packed).hexdigest(), targets=targets,
                  seek_frames=checked, peak=int(np.max(np.abs(linear.astype("i4")))))
    if reference:
        # Compare the new pages with the original continuous bank at equal
        # gain. Use the actual plugin output as an additional 44.1 kHz test.
        old = (reference/path.with_suffix(".vgm").name).read_bytes()
        same_level = raw[:124]+old[124:125]+raw[125:]
        for hz in (44100, 48000):
            expected = render(old, hz)
            compare = render(same_level, hz)
            if not np.array_equal(expected, compare):
                raise ValueError(f"Page transition mismatch {path} at {hz} Hz")
            result[f"checked_{hz}"] = len(compare)
        actual = render(raw, 44100)
        if len(actual) != ticks:
            raise ValueError(f"Duration mismatch {path}")
        peak = int(np.max(abs(linear[:ticks].astype("i4") - actual)))
        # 32/64-bit libvgm builds use different final volume precision.
        if peak > 2:
            raise ValueError(f"Plugin vs. rendering difference {path}, {peak}")
        result["max_plugin_delta"] = peak
    print(result, flush=True)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, nargs="?", default=WORK/"final")
    parser.add_argument("--dll", type=Path, default=PLUGINS/"in_vgm.dll")
    parser.add_argument("--reference", type=Path)
    parser.add_argument("--report", type=Path, default=PROBE/"rr-repair/seek-check.json")
    parser.add_argument("-j", type=int, default=3)
    args = parser.parse_args()
    paths = sorted(args.folder.glob("*.vgz"))
    if len(paths) != 12:
        parser.error("Expected all 12 RR64 VGZ files")
    args.report.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=args.report.parent) as d:
        host = build_host(d)
        with ThreadPoolExecutor(args.j) as pool:
            tracks = list(pool.map(lambda p: check(p, args.dll, host, d, args.reference), paths))
    report = dict(dll=hashlib.sha256(args.dll.read_bytes()).hexdigest(), tracks=tracks)
    args.report.write_text(json.dumps(report, indent=2)+"\n", encoding="utf8")


if __name__ == "__main__":
    main()
