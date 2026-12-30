"""Run the AVSE Brownie Brown sound sequencer and log its individual voices."""

import hashlib
import json
import math
import struct
import subprocess
import tempfile
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

from gba_psg import GbaPsg
from gba_sappy import FPS, ROM, duration, read_gsf, ticks
from ymz280 import YmzWriter


SHA256 = "702e9aa46e4215a85271702e1667f4afcb851a1d4cff6f8c4b0793193d94dd38"
TRACKS = 0x03002ACC
VOICES = 0x03002E0C
RATES = {0: 16384, 1: 8192, 2: 4096, 4: 2048}
CLOCK = 12_582_912  # 128 Hz per step, exact for all four octave settings
PLAYLIST_SHA = "b99d6ea0315b5f7096833ee5b96c557c3182fcceec13813007cf183ba86d1503"
EXTRAS = {
    43: ("Layered Samples (ID 43)", "重なるサンプル音（ID 43）", 150),
    44: ("Stereo Loop (ID 44)", "ステレオループ（ID 44）", 8),
    45: ("Independent Patterns (ID 45)", "独立したパターン（ID 45）", 90),
}
MUSIC = "Sword of Mana"
EFFECTS = "Sword of Mana (Sound Effects)"


@lru_cache(maxsize=1)
def library(path):
    dest, rom, _ = read_gsf(path)
    if dest != ROM or hashlib.sha256(rom).hexdigest() != SHA256:
        raise ValueError("Unsupported Sword of Mana GSF library")
    return rom


def sample(rom, start, stop, loop):
    # The native little-endian WaveData header holds three absolute pointers.
    if not (ROM + 12 <= start < stop <= ROM + len(rom) and start <= loop <= stop
            and struct.unpack_from("<III", rom, start - ROM - 12) == (start, stop, loop)):
        raise ValueError(f"Invalid Brownie Brown sample at {start:#x}")
    return rom[start-ROM:stop-ROM], loop - start if loop != stop else None


def trace(rom, song, seconds):
    """Follow the original ARM VBlank handler. DMA never needs to mix a buffer."""
    from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM, UC_HOOK_CODE, UC_HOOK_MEM_WRITE
    from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0
    from unicorn.arm_const import UC_ARM_REG_R7, UC_ARM_REG_SP, UC_CPU_ARM_TI925T

    u = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    u.ctl_set_cpu_model(UC_CPU_ARM_TI925T)
    for addr, size in ((0x02000000, 0x40000), (0x03000000, 0x8000),
                       (0x04000000, 0x1000), (ROM, len(rom))):
        u.mem_map(addr, size)
    # A PSG rest issued on a PCM track indexes past the four frequency
    # registers into a pan mask. The halfword store at 080A23A8 has no
    # sound effect. Give those two masks private scratch pages.
    for mask in (0x88442211, 0x77BBDDEE):
        u.mem_map(mask & ~4095, 4096)
    u.mem_write(ROM, rom)
    u.reg_write(UC_ARM_REG_SP, 0x03007F00)
    pcm, psg = [], []
    jumps = defaultdict(list)
    starts = set()
    frame = 0

    def store(cpu, access, addr, size, value, context):
        psg.append((frame, addr, size, value))

    def voice(cpu, access, addr, size, value, context):
        # Writing the cursor also retriggers repeated notes of the same pitch.
        if size == 4 and not addr % 16:
            starts.add((addr - VOICES - 4) // 16)

    def jump(cpu, addr, size, context):
        # Opcode F8 jumps to a phrase. F4/F5 are finite repeats, F6/F7 calls.
        jumps[cpu.reg_read(UC_ARM_REG_R7)].append(frame)

    def call(pc):
        u.reg_write(UC_ARM_REG_LR, 0x02010000)
        u.emu_start(pc, 0x02010000, count=20000)
        if u.reg_read(UC_ARM_REG_PC) != 0x02010000:
            raise ValueError(f"AVSE song {song} stalled at frame {frame}")

    u.hook_add(UC_HOOK_MEM_WRITE, store, begin=0x04000060, end=0x0400009F)
    u.hook_add(UC_HOOK_MEM_WRITE, voice, begin=VOICES, end=VOICES + 5*16 - 1)
    u.hook_add(UC_HOOK_CODE, jump, begin=0x080A2434, end=0x080A2434)
    call(0x080A1834)
    u.reg_write(UC_ARM_REG_R0, song)
    call(0x080A16EC)
    call(0x080A1900)  # drain the command queue before the first note
    previous = [None] * 5
    peak = 0
    stopped = False
    for frame in range(round(seconds * FPS)):
        starts.clear()
        call(0x080A1900)
        state = u.mem_read(TRACKS, VOICES + 80 - TRACKS)
        count = 5 if state[0x03002DEE - TRACKS] else 2
        live = 0
        for ch in range(5):
            shift, right, left, start, stop, loop = struct.unpack_from(
                "<BxBBIII", state, VOICES - TRACKS + ch * 16)
            if ch >= count or not start:
                if previous[ch] is not None:
                    pcm.append((frame, ch, 0, 0, 0, 0, 0, 0))
                    previous[ch] = None
                continue
            live += bool(left or right)
            if shift not in RATES:
                raise ValueError(f"Unexpected sample divider {shift}")
            current = (start, stop, loop, RATES[shift], left, right)
            if ch in starts or previous[ch] is None:
                pcm.append((frame, ch, *current))
            elif current != previous[ch]:
                pcm.append((frame, ch, -1, 0, 0, *current[3:]))
            previous[ch] = current
        peak = max(peak, live)
        if not any(active & 1 for active in state[:13*56:56]):
            stopped = True
            break
    return dict(song=song, frames=frame+1, stopped=stopped, jumps=dict(jumps),
                pcm=pcm, psg=psg, peak=peak)


def seam(data, entry, period):
    """Match chip state near the loop, including wave RAM and stereo routing."""
    span = min(120, period, data["frames"] - entry - period)
    if span <= 0:
        raise ValueError("Missing second pass at the loop point")
    regs, voices = {}, {}
    state = {}
    stores, events = iter(data["psg"]), iter(data["pcm"])
    reg, note = next(stores, None), next(events, None)
    for begin in (entry, entry + period):
        for t in range(begin, begin + span):
            while reg and reg[0] <= t:
                _, addr, size, value = reg
                for i in range(size):
                    regs[addr+i] = (value >> (8*i)) & 255
                reg = next(stores, None)
            while note and note[0] <= t:
                frame, ch, start, _, _, hz, left, right = note
                if start > 0:
                    voices[ch] = frame, start, hz, left, right
                elif not start:
                    voices.pop(ch, None)
                else:
                    voices[ch] = *voices[ch][:2], hz, left, right
                note = next(events, None)
            state[t] = regs | {ch: (t-on, *values) for ch, (on, *values) in voices.items()}

    def difference(frame):
        a, b = state[frame], state[frame + period]
        return sum(a.get(k) != b.get(k) for k in a.keys() | b.keys())

    return 1 + min(range(entry, entry + span), key=difference)


def lengths(data):
    """Return VGM loop and end ticks, based on actual infinite jumps."""
    song = data["song"]
    if data["stopped"]:
        if song == 17:
            # The ending continues for six seconds with all PCM levels zero.
            last = max(ev[0] for ev in data["pcm"] if ev[-2] or ev[-1])
            return None, ticks(last + 12)
        return None, ticks(data["frames"] + 3)
    if song == 44:
        # Two hard-panned waves play indefinitely while the sequencer waits.
        # Jump *after* their key-ons, so their cursors are never reset.
        first = ticks(1) + 1
        return first, first + round(25024 * 2 * 44100 / 8192)
    periods = []
    entry = 0
    for track, jumps in data["jumps"].items():
        if len(jumps) < 2:
            raise ValueError(f"Missing second jump in song {song}, track {track}")
        period = jumps[1] - jumps[0]
        if period <= 0 or any(b-a != period for a, b in zip(jumps, jumps[1:])):
            raise ValueError(f"Unstable jump in song {song}, track {track}")
        # A single PSG part drifts one VBlank against all PCM and other
        # PSG parts on these two songs. Anchor the jump to the PCM cycle.
        if (song, track) in ((1, 0), (32, 1)):
            continue
        entry = max(entry, jumps[0] - period)
        periods.append(period)
    if not periods:
        raise ValueError(f"Song {song} has no end or loop")
    if song in (43, 45):
        # Independent ambient patterns would coincide only after 58 minutes
        # or 53 hours. Play two full cycles of the longest part.
        return None, ticks(entry + 2 * max(periods))
    # Put the seam just after a downbeat. This also keeps the chip setup
    # outside a zero-intro loop. The prologue has five different jump times.
    period = math.lcm(*periods)
    first = seam(data, entry, period)
    return ticks(first), ticks(first + period)


def encode(rom, data):
    loop, end = lengths(data)
    if end > ticks(data["frames"]+3):
        raise ValueError(f"Trace too short for song {data['song']}")
    writer = YmzWriter(CLOCK)
    psg = GbaPsg(writer)
    stores = iter(data["psg"])
    store = next(stores, None)
    samples = {}
    notes = 0
    for frame, ch, start, stop, repeat, hz, left, right in data["pcm"]:
        t = ticks(frame)
        if t >= end:
            break
        while store and store[0] <= frame:
            psg.write(ticks(store[0]), *store[1:])
            store = next(stores, None)
        if not start:
            writer.note_off(t, ch)
            continue
        params = hz, left / 255, right / 255
        if start == -1:
            writer.update(t, ch, *params)
        else:
            if start not in samples:
                samples[start] = sample(rom, start, stop, repeat)
            writer.note_on(t, ch, *samples[start], *params)
            notes += 1
    while store and ticks(store[0]) < end:
        psg.write(ticks(store[0]), *store[1:])
        store = next(stores, None)
    if (not notes and not psg.triggers) or psg.warnings or writer.max_pitch_error_cents:
        raise ValueError(f"Invalid AVSE capture of {data['song']}: {psg.warnings}")
    # libvgm changes chip gains when a second device is present. Match
    # the three configurations, retaining the relative levels in a song.
    gain_db = (10.5 if psg.triggers else -1.5) if notes else 4.5
    gain_db = {44: 4.5, 45: 10.5}.get(data["song"], gain_db)
    raw = writer.finish(end, loop, gain_db=gain_db,
                        dmg_volume=232 if psg.triggers and notes else None)
    chips = [name for name, used in (("YMZ280B", notes), ("Game Boy DMG", psg.triggers)) if used]
    return raw, dict(id=data["song"], ticks=end, loop=loop, chips=chips,
                     peak=data["peak"], samples=len(samples), key_ons=notes,
                     psg=psg.channel_triggers, gain=gain_db)


def tracks(folder):
    """Follow the supplied playlist, including its original 91-93 numbering."""
    playlist = (folder / "!playlist.m3u").read_bytes()
    if hashlib.sha256(playlist).hexdigest() != PLAYLIST_SHA:
        raise ValueError("Expected the complete AVSE GSF playlist")
    titles = json.loads(Path(__file__).with_name("mana_titles.json").read_text("utf8"))
    lib = folder / "AGB-AVSE-USA.gsflib"
    library(lib)
    for name in playlist.decode("ascii").splitlines():
        path = folder / name
        addr, patch, tags = read_gsf(path)
        if (addr != 0x080882FA or len(patch) != 1 or tags["_lib"] != lib.name
                or tags["title"] != path.stem[3:] or str(patch[0]) not in titles):
            raise ValueError(f"Invalid AVSE song patch or title in {name}")
        song = patch[0]
        # The prologue needs a whole combined cycle of its five parts.
        seconds = 330 if song == 14 else duration(tags) * 1.25 + 6
        yield lib, song, seconds, path.stem[:2], tags["title"], titles.pop(str(song))
    if titles:
        raise ValueError("Missing AVSE songs")
    for index, (song, (en, ja, seconds)) in enumerate(EXTRAS.items(), 1):
        yield lib, song, seconds, f"{index:02}", en, ja


def convert(task):
    lib, song, seconds, number, en, ja = task
    rom = library(lib)
    data = trace(rom, song, seconds)
    raw, info = encode(rom, data)
    return number, en, ja, raw, info


def package(results, cover, tag):
    import package_txt

    files = {MUSIC: {}, EFFECTS: {}}
    songs = {MUSIC: [], EFFECTS: []}
    for number, en, ja, raw, info in results:
        song = info["id"]
        extra = song in EXTRAS
        name = EFFECTS if extra else MUSIC
        artist = ("Tsukasa Masuko", "増子司") if extra else ("Kenji Ito", "伊藤賢治")
        notes = f"AVSE ID {song}. Brownie Brown driver on " + " + ".join(info["chips"]) + "."
        if extra:
            notes += " Outside the GSF playlist. Editorial title."
            if song != 44:
                notes += " Excerpt with two passes of the longest part."
        elif number in ("91", "92", "93"):
            notes += " Japanese title supplied by the editor."
        fields = [en, ja, name, "新約 聖剣伝説" + ("（効果音）" if extra else ""),
                  "Nintendo Game Boy Advance", "ゲームボーイアドバンス",
                  *artist, "2003-08-29", "denjhang", notes]
        gd3 = 20 + struct.unpack_from("<I", raw, 20)[0]
        vgm = tag(raw[:gd3], fields)
        stem = number + " " + en
        files[name][stem + ".vgm"] = vgm
        songs[name].append((stem + ".vgz", vgm))
    for name, items in files.items():
        items[name + ".m3u"] = "".join(n + "\r\n" for n in items).encode("ascii")
        items[name + ".txt"] = package_txt.mana_notes(songs[name], name == EFFECTS)
        items[name + ".png"] = cover
    return files


def build(source, cover, tag, jobs):
    if not 1 <= jobs <= 32:
        raise ValueError("--jobs must be between 1 and 32")
    with tempfile.TemporaryDirectory() as tmp:
        folder = source
        if source.is_file():
            folder = Path(tmp)
            try:
                subprocess.run(["tar", "-xf", str(source.resolve()), "-C", tmp,
                                "AGB-AVSE-USA.gsflib", "!playlist.m3u", "*.minigsf"], check=True)
            except (OSError, subprocess.CalledProcessError) as exc:
                raise ValueError("Cannot unpack Sword of Mana with tar. Supply an extracted folder.") from exc
        tasks = list(tracks(folder))
        if jobs == 1:
            return package(map(convert, tasks), cover, tag)
        with ProcessPoolExecutor(jobs) as pool:
            return package(pool.map(convert, tasks), cover, tag)
