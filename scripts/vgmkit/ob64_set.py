"""Make individual YMF292 Mini logs from the captured Japanese Ogre Battle 64 set."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
import gzip
import json
from pathlib import Path
import traceback

import numpy as np

from ob64 import LATENCY, ROOT, RATE
from ob64_bank import memory, instrument
from ob64_capture import CACHE, seconds
from ob64_events import Note, Sample, BLOCK, ATTACK_PAD, load_song
from ob64_mini import Mini, pack
from ob64_scsp import encode, make_bank

OUT = CACHE / "final"
TRIM = {"01":.89, "61":.66}
# Quiet points for muting only the final DSP return, measured on the
# 44.1 kHz output. The direct slots and total duration are unchanged.
ROOM_TAIL_TICKS = {"06":34, "08":102, "18":44, "42":106, "43":173, "50":61, "61":29}


@lru_cache(maxsize=1)
def source_memory():
    # MiniUSFs select sequences; their instrument table and ROM are shared.
    return memory(next((ROOT/"local/roms/N64").glob("Ogre Battle 64*.7z")))


@lru_cache(maxsize=None)
def wave(book):
    info, pcm = instrument(*source_memory(), book)
    values = np.frombuffer(pcm, "<i2")
    loop = info["loop_start"]
    if loop is not None:
        values = values[:info["loop_end"]]
        loop += ATTACK_PAD
    return Sample(np.pad(values, (ATTACK_PAD, 0)), loop)


def song(key, tags):
    if key == "01":
        # Reuse the audited 66-second take, including its full release.
        notes, bank, _ = load_song()
        return notes, bank, len(notes), 0
    rows = np.fromfile(CACHE/(key+".bin"), "<i4").reshape(-1, 32)
    rows = rows[np.lexsort((rows[:,0], rows[:,1]))]
    if not np.array_equal((rows[:,5]+2*BLOCK*rows[:,3]) % 65536, rows[:,15]):
        raise ValueError("Bad resampler phase")
    slots = {state:i for i,state in enumerate(np.unique(rows[:,1]))}
    if len(slots) > 24:
        raise ValueError("Too many simultaneous slots")
    starts = np.flatnonzero(rows[:,4] & 1)
    bank, notes = {}, []
    frames = tags["frames"]
    fade = round(seconds(tags.get("fade", "0"))*RATE)
    # Keep the beginning of each block on its native sample grid. The USF
    # emulator can queue more blocks than the final AI buffer consumes.
    last = (frames-LATENCY-1)//BLOCK
    deviations = 0
    for a in np.split(rows, starts[1:]):
        if (not a[0,4] or np.any(np.diff(a[:,0])!=1) or np.any(a[:,2]!=a[0,2])
                or np.any(a[:,1]!=a[0,1]) or not np.array_equal(a[:-1,15], a[1:,5])):
            raise ValueError("Unexpected note boundary")
        start = int(a[0,0])*BLOCK+LATENCY
        a = a[:max(0, last-int(a[0,0]))]
        if not len(a):
            continue
        book = int(a[0,2])
        w = wave(book)
        pitch = a[:,3].astype(np.int64)
        if pitch.min() <= 0:
            raise ValueError(f"Zero pitch for {book:x}")
        pos = ((pitch.cumsum()-pitch)*BLOCK//32768)+ATTACK_PAD
        mask = pos >= len(w.pcm)
        if w.loop is not None:
            pos[mask] = w.loop+(pos[mask]-w.loop)%(len(w.pcm)-w.loop)
        else:
            pos[mask] = len(w.pcm)-1
        error = abs(a[:,16].astype(np.int16).astype(int)-w.pcm[pos])
        # A released N64 voice can continue beyond the sustain-loop end.
        # Track these boundary differences separately from attack mismatches.
        if error[0] > 37:
            raise ValueError(f"Attack mismatch at {start} for {book:x}")
        deviations += int(np.count_nonzero(error > 37))
        lr = (a[:,8:10].astype(float)+a[:,10:12])/(2.*65536*32768)
        dry = lr*(a[:,13:14]/32768)
        wet = lr.sum(axis=1)*a[:,12]*(23170/32768**2)
        gain = np.column_stack((dry,wet))
        if fade:
            t = start+(np.arange(len(a))+.5)*BLOCK
            gain *= np.clip((frames-t)/fade,0,1)[:,None]
        if not gain.max() or not a[:,14].max():
            continue
        bank[book] = w
        notes.append(Note(start,book,pitch,gain,np.sqrt(a[:,14]),slots[a[0,1]]))
        notes[-1].wide_send = bool(a[0,12] > a[0,13])
    return sorted(notes,key=lambda n:n.start), bank, len(starts), deviations


class SetMini(Mini):
    def __init__(self, shots):
        super().__init__()
        self.shots = shots

    def protect(self, notes, bank, stop, ratios):
        original = ratios.copy()
        super().protect(notes, bank, stop, ratios)
        if not self.shots:
            for book in self.one_shot:
                ratios[book] = original[book]
            self.one_shot.clear()


def convert(key, tags, out, trim, fast):
    notes, bank, count, deviations = song(key, tags)
    # Preserve the verified opening. Give larger ensembles space for their
    # additional instruments, never reducing the protected woodwind rates.
    budget = 256 if key=="01" else min(408, max(256, 8*len(bank)))
    while True:
        m = SetMini(True)
        # A single-use PCM16 sample absorbs its gain envelope. Restore
        # the original control curves before retrying a smaller bank.
        original = [(n, n.gain.copy()) for n in notes if bank[n.book].loop is None]
        try:
            patches, image = make_bank(notes,bank,budget*1024,m)
            break
        except ValueError as e:
            if "RAM overflow" not in str(e):
                raise
            for n, gain in original:
                n.gain = gain
            m = SetMini(False)
            try:
                patches, image = make_bank(notes,bank,budget*1024,m)
                break
            except ValueError as e:
                if "RAM overflow" not in str(e) or budget <= 192:
                    raise
                budget -= 16
    tags["ripper"] = "Denjhang"
    frames = RATE*66 if key=="01" else tags["frames"]
    log = encode(notes,patches,image,tags,.2,10.,m,frames=frames,compact=True,trim=trim,
                 room_tail_ticks=ROOM_TAIL_TICKS.get(key,0))
    if key=="01":
        m.report()
    if len(m.stats)!=len(notes):
        raise ValueError("Missing note audit")
    stats = np.array(m.stats)
    result = dict(source_starts=count,notes=len(notes),bank=len(image),patches=len(bank),
                  mismatched_blocks=deviations,frames=frames,trim=trim,
                  steps=float(stats[:,4].max()),release=float(stats[:,6].max()),
                  audible_jumps=int(np.sum(stats[:,4]>24)),budget=budget,
                  pcm16=sum(p.pcm16 for p in patches.values()))
    packed = gzip.compress(log, compresslevel=9,mtime=0)
    if not fast:
        packed = pack(log, packed)
    result.update(vgm=len(log), vgz=len(packed))
    for ext,b in ((".vgm",log),(".vgz",packed)):
        path = out/(tags["name"]+ext)
        tmp = path.with_suffix(ext+".tmp")
        tmp.write_bytes(b)
        tmp.replace(path)
    (out/(key+".json")).write_text(json.dumps(result,indent=2),encoding="utf8")
    print(key,result,flush=True)


def worker(job):
    key,tags,out,trim,fast = job
    try:
        convert(*job)
    except Exception:
        s = traceback.format_exc()
        (out/(key+".err")).write_text(s,encoding="utf8")
        print(key,s.splitlines()[-1],flush=True)
        return key


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("keys",nargs="*")
    p.add_argument("--out",type=Path,default=OUT)
    p.add_argument("-j", type=int,default=3)
    p.add_argument("--trim",type=float)
    p.add_argument("--fast",action="store_true")
    p.add_argument("--resume",action="store_true")
    args = p.parse_args()
    args.out.mkdir(parents=True,exist_ok=True)
    tags = json.loads((CACHE/"songs.json").read_text("utf8"))
    jobs = []
    for k in args.keys or tags:
        if args.resume and (args.out/(k+".json")).exists():
            continue
        jobs.append((k,tags[k],args.out,args.trim or TRIM.get(k,.78),args.fast))
    with ProcessPoolExecutor(args.j) as pool:
        failed = list(filter(None,pool.map(worker,jobs)))
    if failed:
        raise SystemExit("Failed "+" ".join(failed))


if __name__=="__main__":
    main()
