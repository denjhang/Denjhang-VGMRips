"""Run the original MP2K drivers in the three local Swordcraft Story GSF sets.

Only the driver runs. The mixer keeps the original polyphony, channel lifetime
and stealing decisions. We read its voice state, never the mixed PCM buffer.
"""

import hashlib
import struct
import zlib
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Driver:
    code: str
    patch: int
    width: int
    mono: bool
    routines: tuple[int, int, int, int] | None = None


# SHA-256 of the decompressed cartridge, excluding the GSF load record.
DRIVERS = {
    "ad5066bcd869b3681753391a52b44da60485c049b319d6f1d4714e4cf45f9939":
        Driver("AB4J", 0x081DA838, 1, False),
    "fd602eeb7b2026f4e35a14d3d43222445d909cbbfca25cb374e73f02c5c60f11":
        Driver("BSKJ", 0x082F1BC4, 2, True),
    "44bb130268bcb07c65bd066d7f0a6dbf62334b61fc951f8b963dbf94e5652bd5":
        Driver("B3CJ", 0x08BCF3DC, 2, True),
}
ROM = 0x08000000
FPS = 16_777_216 / 280_896


def ticks(frame):
    return round(frame * (44100 * 280896) / 16777216)


def read_gsf(path):
    data = Path(path).read_bytes()
    magic, reserved, size, crc = struct.unpack_from("<4sIII", data)
    pos = 16 + reserved
    packed = data[pos:pos + size]
    if magic != b"PSF\x22" or len(packed) != size or zlib.crc32(packed) != crc:
        raise ValueError(f"Invalid GSF header or CRC in {path}")
    program = zlib.decompressobj()
    blob = program.decompress(packed, 0x2000000 + 13)
    if not program.eof or len(blob) > 0x2000000 + 12 or len(blob) < 12:
        raise ValueError(f"Invalid GSF payload in {path}")
    entry, dest, length = struct.unpack_from("<III", blob)
    if entry != ROM or length != len(blob) - 12:
        raise ValueError(f"Unsupported GSF layout in {path}")
    trailer = data[pos + size:]
    tags = {}
    if trailer.startswith(b"[TAG]"):
        for line in trailer[5:].decode("utf-8", "replace").splitlines():
            key, _, value = line.partition("=")
            tags[key.strip().lower()] = value.strip()
    return dest, blob[12:], tags


def library(path):
    addr, data, _ = read_gsf(path)
    driver = DRIVERS.get(hashlib.sha256(data).hexdigest())
    if addr != ROM or driver is None:
        raise ValueError(f"Unsupported Swordcraft Story GSF library: {path}")
    return driver, data


def read_song(path, driver, name):
    dest, data, tags = read_gsf(path)
    if (tags.get("_lib", "").lower() != name.lower() or dest != driver.patch
            or len(data) != driver.width):
        raise ValueError(f"Unexpected miniGSF library or song patch: {path}")
    return int.from_bytes(data, "little"), tags


def wave(rom, address):
    p = address - ROM
    if not 0 <= p <= len(rom) - 16:
        raise ValueError(f"Invalid WaveData address {address:#x}")
    kind, flags, rate, loop, size = struct.unpack_from("<HHIII", rom, p)
    if kind or not rate or not size or p + 16 + size > len(rom) or (flags & 0xC000 and loop >= size):
        raise ValueError(f"Invalid or unsupported WaveData at {address:#x}")
    return rom[p + 16:p + 16 + size], loop if flags & 0xC000 else None, rate / 1024


def _word(buf, offset):
    return struct.unpack_from("<I", buf, offset)[0]


class Player:
    """Call the same four Thumb routines as the GSF ripper's playback stub."""

    def __init__(self, driver, rom, song):
        from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM, UC_HOOK_INTR, UC_HOOK_MEM_READ
        from unicorn import UC_HOOK_MEM_WRITE, UC_HOOK_CODE
        from unicorn.arm_const import UC_ARM_REG_SP, UC_CPU_ARM_TI925T
        self.cpu = u = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        u.ctl_set_cpu_model(UC_CPU_ARM_TI925T)
        self.psg = []
        self.frame = 0
        for addr, size in ((0x02000000, 0x40000), (0x03000000, 0x8000),
                           (0x04000000, 0x1000), (ROM, (len(rom) + 4095) & ~4095)):
            u.mem_map(addr, size)
        u.mem_write(ROM, rom)
        u.reg_write(UC_ARM_REG_SP, 0x03007E00)
        if driver.routines:
            init, start, self.main, self.vsync = driver.routines
        else:
            stub = 8 + (int.from_bytes(rom[:3], "little") << 2)
            a, b, c, self.vsync = struct.unpack_from("<4I", rom, stub + 0xD8)
            if driver.code == "B3CJ":
                init, start, self.main = a, b, c
            else:
                start, self.main, init = a, b, c

        # SoundInit polls for the transition into scanline 159 to set timer 0.
        def video(cpu, access, addr, size, value, user):
            cpu.mem_write(addr, bytes([159 if cpu.mem_read(addr, 1)[0] != 159 else 0]))

        def sound(cpu, access, addr, size, value, user):
            self.psg.append((self.frame, addr, size, value))

        u.hook_add(UC_HOOK_INTR, self._bios)
        u.hook_add(UC_HOOK_MEM_WRITE, sound, begin=0x04000060, end=0x0400009F)
        h = u.hook_add(UC_HOOK_MEM_READ, video, begin=0x04000006, end=0x04000006)
        self._run(init)
        u.hook_del(h)
        self.info = int.from_bytes(u.mem_read(0x03007FF0, 4), "little")
        self._run(start, song)
        info = u.mem_read(self.info, 0x50)
        if info[:4] != b"Smsh" or not 1 <= info[6] <= 12:
            raise ValueError("MP2K sound engine did not initialize")
        self.channels = info[6]
        self.reverb = info[5]
        self.rate = _word(info, 16) * FPS
        self.div = _word(info, 24)
        self.master = info[7] + 1
        self.buffer = self.info + 0x50
        self.cgb = _word(info, 0x1C)

        def on_mix(cpu, addr, size, user):
            self.before = cpu.mem_read(self.buffer, self.channels * 64)

        u.hook_add(UC_HOOK_CODE, on_mix, begin=self.mixer, end=self.mixer)
        ptr = _word(info, 0x24)
        # Some Sting games register up to twenty music players.
        for _ in range(32):
            player = u.mem_read(ptr, 64)
            if _word(player, 0) and not _word(player, 4) & 0x80000000:
                self.player = ptr
                self.tracks = _word(player, 0x2C)
                self.ntracks = player[8]
                break
            ptr = _word(player, 0x3C)
            if not ptr:
                raise ValueError(f"MP2K did not start song {song}")
        else:
            raise ValueError("Invalid MP2K player chain")

    def _bios(self, cpu, number, user):
        from unicorn.arm_const import UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2
        call = cpu.mem_read(cpu.reg_read(UC_ARM_REG_PC) - 2, 1)[0]
        if number != 2 or call != 11:
            raise ValueError(f"Unexpected BIOS service {call:#x}")
        src, dst, control = (cpu.reg_read(i) for i in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2))
        unit = 4 if control & 0x4000000 else 2
        count = control & 0x1FFFFF
        if control & 0x1000000:
            block = bytes(cpu.mem_read(src, unit)) * count
        else:
            block = bytes(cpu.mem_read(src, unit * count))
            if src >= ROM and block[:2] == b"\x43\x79":
                self.mixer = dst
        cpu.mem_write(dst, block)

    def _run(self, addr, arg=0):
        from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_R0, UC_ARM_REG_PC
        u = self.cpu
        u.reg_write(UC_ARM_REG_R0, arg)
        u.reg_write(UC_ARM_REG_LR, 0x0203FF01)
        end = 0x0203FF00
        u.emu_start(addr, end, count=300_000)
        if u.reg_read(UC_ARM_REG_PC) != end:
            raise ValueError(f"MP2K frame {self.frame} exceeded instruction budget")

    def step(self):
        self._run(self.vsync)
        # The CPUSet copy of SoundMainRAM is the boundary between sequencing
        # and mixing. START is consumed inside it, including same-key retriggers.
        self.before = None
        self._run(self.main)
        if self.before is None:
            raise ValueError("MP2K skipped the mixer")
        after = self.cpu.mem_read(self.buffer, self.channels * 64)
        self.frame += 1
        return self.before, after

    def position(self):
        """Track PCs, wait counters and active pattern stacks after the tick."""
        p = self.cpu.mem_read(self.tracks, self.ntracks * 80)
        state = bytearray()
        for i in range(0, len(p), 80):
            if p[i] & 0x80:
                state.append(i // 80)
                state.extend(p[i+1:i+4])
                state.extend(p[i+64:i+68+4*p[i+2]])
        return state


def duration(tags):
    time = 0.0
    for part in tags["length"].split(":"):
        time = time * 60 + float(part)
    if not 0 < time <= 3600:
        raise ValueError("Invalid GSF duration")
    return time


def trace(driver, rom, song, seconds, *, stop_on_idle=False, player_type=Player):
    player = player_type(driver, rom, song)
    pcm, positions = [], []
    previous = [None] * player.channels
    peak = idle = 0
    for frame in range(round(seconds * FPS)):
        before, after = player.step()
        positions.append(zlib.crc32(player.position()))
        count = 0
        for ch in range(player.channels):
            i = 64 * ch
            status = before[i]
            start = bool(status & 0x80)
            active = status & 0xC7 and not (start and status & 0x40)
            prev = previous[ch]
            if not active or not (after[i] & 0xC7 or start):
                if prev is not None:
                    pcm.append((frame, ch, 0, 0, 0, 0))
                    previous[ch] = None
                continue
            count += 1
            address = _word(before, i+36)
            # MP2K's fractional cursor has 23 fraction bits. Fixed-rate
            # instruments consume exactly one byte per mixer sample.
            step = 1 << 23 if before[i+1] & 8 else _word(before, i+32) * player.div
            if driver.mono:
                # Retain the two track levels before the mono mixer sums them.
                env = (after[i+9] * player.master) >> 4
                left, right = (env * before[i+k] >> 8 for k in (3, 2))
            else:
                left, right = after[i+11], after[i+10]
            current = (address, step, left, right)
            if start or current != prev:
                pcm.append((frame, ch, address if start or prev is None else -1, step, left, right))
                previous[ch] = current
        peak = max(peak, count)
        if stop_on_idle and not positions[-1] and not count:
            psg = player.cpu.mem_read(player.cgb, 4 * 64)
            idle = 0 if any(f & 0xC7 for f in psg[::64]) else idle + 1
            if idle >= 8:
                break
        else:
            idle = 0
    # Break the Unicorn -> Python callback -> Player -> Unicorn cycle.
    # Otherwise a worker can retain several full cartridges between GC runs.
    player.cpu = None
    return dict(pcm=pcm, psg=player.psg, rate=player.rate, reverb=player.reverb,
                positions=positions, peak=peak, channels=player.channels)
