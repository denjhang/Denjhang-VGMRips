"""Render a VGZ set in isolated copies of XMPlay's Winamp input plugin.

    python -B scripts/vgmkit/n64_check.py FOLDER -j 4 --watch 10 --idle 120

The report and the content-addressed playback cache live in set-check. A
single run without --watch examines all files present when it starts.
Set VGMKIT_XMPLAY_PLUGINS for the in_vgm.dll / in_vgm.ini directory
and VGMKIT_CSC for the .NET Framework C# compiler if necessary.
"""

import argparse
import concurrent.futures
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import tempfile
import time
import uuid
import wave
import zlib


PROBE = Path(__file__).resolve().parents[2] / ".tools/ob64-probe"
CHECK = PROBE / "set-check"
PLUGINS = Path(os.environ.get("VGMKIT_XMPLAY_PLUGINS", r"D:\Program Files (x86)\xmplay\xmplay40\Plugins"))
CSC = Path(os.environ.get("VGMKIT_CSC") or
           Path(os.environ.get("SystemRoot", r"C:\Windows")) / "Microsoft.NET/Framework/v4.0.30319/csc.exe")
HOST_SOURCE = Path(__file__).resolve().with_name("windows") / "Host.cs"


def build_host(folder):
    """Build the local Winamp ABI harness once per run in a private directory."""
    folder = Path(folder).resolve()
    subprocess.run([CSC.resolve(), "/nologo", "/platform:x86", "/out:host.exe", HOST_SOURCE],
                   cwd=folder, check=True)
    return folder / "host.exe"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def write_report(path, obj):
    tmp = path.with_suffix("." + uuid.uuid4().hex + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def tail_stats(path, frames, music_end):
    # Examine music before the plugin's configured pause. DSP output can
    # continue into the pause, which is measured separately using "last".
    with wave.open(str(path), "rb") as wav:
        if (wav.getframerate(), wav.getnchannels(), wav.getsampwidth(), wav.getnframes()) != (
                44100, 2, 2, frames):
            raise ValueError("Bad WAV capture format or length")
        start = max(0, music_end - 44100)
        wav.setpos(start)
        data = wav.readframes(music_end - start)
        if len(data) != 4 * (music_end - start):
            raise ValueError("Short WAV capture")

    def peak(buf):
        return max((abs(v) for (v,) in struct.iter_unpack("<h", buf)), default=0)

    return {"tailPeak1s": peak(data), "tailPeak10ms": peak(data[-441*4:]),
            "endPeak": peak(data[-4:])}


def render(data, files, pause_ms):
    raw = gzip.decompress(data)
    if len(raw) < 0x40 or raw[:4] != b"Vgm ":
        raise ValueError("Invalid VGM header")
    ticks, loop, loop_ticks = struct.unpack_from("<III", raw, 0x18)
    with tempfile.TemporaryDirectory(prefix="play-", dir=CHECK) as folder:
        run = Path(folder)
        for name, content in files.items():
            (run / name).write_bytes(content)
        (run / "test.vgm").write_bytes(data)
        result = subprocess.run([str(run / "host.exe"), "--wav"], cwd=run,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                timeout=630, creationflags=subprocess.CREATE_NO_WINDOW)
        log = result.stdout.decode("ascii", "replace")
        fmt = re.search(r"Format (\d+) Hz, (\d+) channels, (\d+) bits", log)
        fields = dict(re.findall(r"(\w+)=(\d+|True|False)\b", log))
        keys = ("frames", "nonzero", "peak", "last", "energy", "fullScaleSamples", "ElapsedMs")
        if not fmt or "EOF" not in fields or any(k not in fields for k in keys):
            raise ValueError(f"host exit {result.returncode}: {log[-1200:]}")
        stat = {k: int(fields[k]) for k in keys}
        rate, channels, bits = map(int, fmt.groups())
        frames = stat["frames"]
        pause = (pause_ms[bool(loop)] * rate + 500) // 1000
        music_end = max(0, frames - pause)
        first = re.search(r"Nonzero:\s*(\d+):", log)
        stat.update(EOF=fields["EOF"] == "True", exitCode=result.returncode,
                    rate=rate, channels=channels, bits=bits, ticks=ticks,
                    loopTicks=loop_ticks if loop else 0, pauseFrames=pause,
                    expectedFrames=None if loop else ticks + pause,
                    first=int(first[1]) if first else None,
                    trailingZeroFrames=frames-stat["last"]-1 if stat["nonzero"] else frames,
                    seconds=frames / rate)
        errors = []
        if result.returncode or not stat["EOF"]:
            errors.append("playback")
        if (rate, channels, bits) != (44100, 2, 16):
            errors.append("format")
        if frames <= 44000 or (not loop and abs(music_end - ticks) > 1) or (
                loop and music_end < ticks - 1):
            errors.append("duration")
        if not stat["nonzero"] or not stat["peak"] or not stat["energy"]:
            errors.append("silent")
        if stat["fullScaleSamples"]:
            errors.append("fullScale")
        if not result.returncode:
            stat.update(tail_stats(run / "output.wav", frames, music_end))
        if errors:
            stat["log"] = log[-1500:]
        return dict(stat, errors=errors, ok=not errors)


def check(path, files, pause_ms, cache):
    import msvcrt

    entry = {"path": str(path)}
    try:
        data = path.read_bytes()
        key = digest(data)
        entry.update(sha256=key, size=len(data))
        target = cache / (key + ".json")
        # A Windows byte-range lock is released even after a worker crashes.
        # Duplicate tracks and overlapping scans share a single render.
        with target.with_suffix(".lock").open("a+b") as lock:
            deadline = time.monotonic() + 660
            while True:
                try:
                    msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    if time.monotonic() >= deadline:
                        raise
                    time.sleep(.25)
            if target.exists():
                return dict(entry, cached=True, **json.loads(target.read_text(encoding="utf-8")))
            result = render(data, files, pause_ms)
            if not result["exitCode"]:
                write_report(target, result)
            return dict(entry, cached=False, **result)
    except (OSError, ValueError, EOFError, zlib.error, wave.Error, subprocess.TimeoutExpired) as exc:
        return dict(entry, ok=False, errors=[str(exc)])


def scan(paths):
    for path in paths:
        if path.is_dir():
            yield from (p for p in path.rglob("*.vgz") if p.is_file())
        elif path.is_file() and path.suffix.lower() == ".vgz":
            yield path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", type=Path, nargs="+")
    parser.add_argument("-j", "--jobs", type=int, default=min(4, os.cpu_count() or 1))
    parser.add_argument("--watch", type=float, default=0, help="rescan interval in seconds")
    parser.add_argument("--idle", type=float, default=120, help="stop after this many idle seconds")
    args = parser.parse_args()
    if args.jobs < 1 or args.watch < 0 or args.idle < 0:
        parser.error("Set positive jobs and nonnegative intervals")
    paths = [p.resolve() for p in args.paths]
    if not args.watch and any(not p.exists() for p in paths):
        parser.error("Input not found")
    files = {name: (PLUGINS / name).read_bytes() for name in ("in_vgm.dll", "in_vgm.ini")}
    with tempfile.TemporaryDirectory(prefix="vgmkit-host-") as folder:
        files["host.exe"] = build_host(folder).read_bytes()
    ini = files["in_vgm.ini"].decode("latin1")
    options = dict(re.findall(r"(?im)^(PauseNoLoop|PauseLoop|SCSP Bypass DSP)\s*=\s*(\w+)", ini))
    pauses = (int(options.get("PauseNoLoop", 1000)), int(options.get("PauseLoop", 0)))
    # Classic csc embeds a fresh module ID in every executable.
    profile = {name: digest(content) for name, content in files.items() if name != "host.exe"}
    profile.update(host_source=digest(HOST_SOURCE.read_bytes()), csc=digest(CSC.read_bytes()))
    profile["checker"] = digest(Path(__file__).read_bytes())
    cache = CHECK / "cache" / digest(json.dumps(profile, sort_keys=True).encode())
    cache.mkdir(parents=True, exist_ok=True)
    report = CHECK / ("report-" + uuid.uuid4().hex[:12] + ".json")
    print("Report", report, flush=True)
    seen, records = {}, {}

    def save():
        failures = sum(not row["ok"] for row in records.values())
        write_report(report, dict(profile=profile, options=options, total=len(records),
                                  failed=failures, tracks=[records[p] for p in sorted(records)]))
        return failures

    idle_since = time.monotonic()
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.jobs) as pool:
        while True:
            pending = []
            current = set(scan(paths))
            for removed in seen.keys() - current:
                seen.pop(removed)
                records.pop(removed, None)
            for path in sorted(current):
                try:
                    info = path.stat()
                except FileNotFoundError:
                    continue
                stamp = (info.st_mtime_ns, info.st_size)
                if seen.get(path) != stamp:
                    seen[path] = stamp
                    pending.append(pool.submit(check, path, files, pauses, cache))
            for task in concurrent.futures.as_completed(pending):
                row = task.result()
                path = Path(row["path"])
                records[path] = row
                save()
                print("OK" if row["ok"] else "FAIL", path.name,
                      "cached" if row.get("cached") else "render",
                      "frames", row.get("frames"), "peak", row.get("peak"),
                      "fullScale", row.get("fullScaleSamples"), row["errors"], flush=True)
            failed = save()
            if pending:
                idle_since = time.monotonic()
            if not args.watch or time.monotonic()-idle_since >= args.idle:
                break
            time.sleep(args.watch)
    print("Total", len(records), "failed", failed, "report", report, flush=True)
    return int(bool(failed) or not records)


if __name__ == "__main__":
    raise SystemExit(main())
