"""Capture Richman 2 from a local DOS installation using its two AdLib drivers.

Only the executable revisions identified below are supported. The driver
segments run in Unicorn with private memory, a dummy BIOS timer and port
callbacks. No native DOS code runs on the host. Output VGM files include
the metadata and measured release durations from the 1.00 catalog.
"""

import argparse
import bisect
import hashlib
import json
import math
from pathlib import Path
import struct
import unicorn as uc
from unicorn.x86_const import (
    UC_X86_INS_IN,
    UC_X86_INS_OUT,
    UC_X86_REG_CS,
    UC_X86_REG_DS,
    UC_X86_REG_EFLAGS,
    UC_X86_REG_ES,
    UC_X86_REG_IP,
    UC_X86_REG_SP,
    UC_X86_REG_SS,
)


def u16(b, i):
    return struct.unpack_from("<H", b, i)[0]


def sha(b):
    return hashlib.sha256(b).hexdigest()


# First layer of the two supported executable images. Decode literals and
# backward copies using each loader's own lengths and distance tables.
def lz(n, h):
    b = h[16 * u16(h, 8) :]
    p = u16(h, 22) * 16
    c = b[p:]
    ptr = 0
    t = 0
    nt = 0
    out = bytearray()

    def byte():
        nonlocal ptr
        ptr += 1
        return b[ptr - 1]

    def word():
        return byte() + 256 * byte()

    def more():
        nonlocal t, nt
        t = word()
        nt = 16

    def bit():
        nonlocal t, nt
        val = t % 2
        t >>= 1
        nt -= 1
        if nt == 0:
            more()
        return val

    def bits(k):
        r = 0
        for _ in range(k):
            r = r * 2 + bit()
        return r

    more()
    if n == "RUN":
        while True:
            if not bit():
                out.append(byte())
                continue
            k = bits(2)
            if k < 2:
                k = 2 * k + bit()
                if k != 0:
                    k = 2 * k + bit()
                    if k >= 5:
                        k = 2 * k + bit()
                ln = c[0x347 + k]
                if k > 12:
                    k = (k & 3) * 2 + bit()
                    if k >= 5:
                        k = 2 * k + bit()
                    ln = c[0x352 + k]
                    if k > 12:
                        k = (k & 3) * 2 + bit()
                        if k >= 5:
                            k = 2 * k + bit()
                        ln = c[0x35D + k]
                    elif ln == 25:
                        ext = byte()
                        if ext == 255:
                            break
                        if ext == 254:
                            continue
                        ln += ext
            else:
                ln = k
            hi = 0
            if ln != 2 and not bit():
                k = bits(3)
                if k >= 2:
                    k = k * 2 + bit()
                    if k >= 8:
                        k = 2 * k + bit()
                        if k >= 23:
                            k = 2 * k + bit()
                hi = c[0x36D + k] if k < 23 else k & 0xDF
            d = hi * 256 + byte()
            assert d > 0 and d <= len(out), (hex(ptr), d, ln, len(out))
            for i in range(ln):
                out.append(out[-d])
        reloc = []
        while nb := byte():
            seg = word()
            for i in range(nb):
                off = word()
                reloc.append((seg, off, u16(out, seg * 16 + off)))
        ss, sp, cs, ip = [word() for _ in range(4)]
    elif n == "SS":
        while True:
            if bit():
                out.append(byte())
                continue
            if not bit():
                ln = 2 + bits(2)
                d = 256 - byte()
            else:
                x = word()
                d = 8192 - ((x & 255) + ((x >> 11) << 8))
                ln = (x >> 8) & 7
                if ln:
                    ln += 2
                else:
                    ln = byte()
                    if not ln:
                        break
                    if ln == 1:
                        continue
                    ln += 1
            assert d > 0 and d <= len(out), (hex(ptr), d, ln, len(out))
            for i in range(ln):
                out.append(out[-d])
        ptr = p + 0x158
        reloc = []
        loc = 0
        while True:
            q = byte()
            if not q:
                q = word()
                if not q:
                    loc += 0xFFF0
                    continue
                if q == 1:
                    break
            loc += q
            reloc.append((loc // 16, loc % 16, u16(out, loc)))
        ip, cs, sp, ss = struct.unpack_from("<4H", c)
    return bytes(out), reloc, [cs, ip, ss, sp]


# Expand the inner EXEPACK image from its high end. Neither driver needs fixups.
def expanded(n, h):
    b, _, regs = lz(n, h)
    p = regs[0] * 16
    ip, cs, _, _, sp, ss, size, mark = struct.unpack_from("<8H", b, p)
    assert mark == 0x4252 and ss == size
    ptr = p
    while b[ptr - 1] == 255:
        ptr -= 1
    out = bytearray(size * 16)
    dst = len(out)
    while True:
        op = b[ptr - 1]
        ln = u16(b, ptr - 3)
        ptr -= 3
        assert op in [176, 177, 178, 179] and ln <= dst, (op, ln, dst, ptr)
        dst -= ln
        if op & 2:
            ptr -= ln
            out[dst : dst + ln] = b[ptr : ptr + ln]
        else:
            ptr -= 1
            out[dst : dst + ln] = b[ptr : ptr + 1] * ln
        if op & 1:
            break
    assert ptr == dst
    out[:ptr] = b[:ptr]
    return bytes(out)


def module(root, n):
    path = root / (n + ".EXE")
    expected = {
        "SS": "61c0b4985b006cf1f3d610a85162538fa806f24783a904619adc9c40bb178055",
        "RUN": "ac2bf9c5432a70d781164bd069108aac6eaf806a90fdea35f2c9538446a14f48",
    }
    h = path.read_bytes()
    if sha(h) != expected[n]:
        raise ValueError(f"Unsupported revision of {path}")
    start = 0xF070 if n == "SS" else 0x2F040
    return expanded(n, h)[start : start + 0x1729]


def pack(*w):
    return struct.pack("<" + "H" * len(w), *w)


class Driver:
    def __init__(self, k, mod, source):
        self.source = source
        name = "SS" if k == "SS" else "RUN"
        self.off = off = 6 if name == "SS" else 0
        assert sha(mod) == (
            "82a128e88962f752e4cdae0e6da03b77394339529dc018108e6ce06160977d16"
            if off
            else "328cf90908e1672cb025efd301e648c1e93a4f756758d8b46ec55e0276f60314"
        )
        self.u = m = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_16)
        m.mem_map(0, 0x70000, uc.UC_PROT_READ | uc.UC_PROT_WRITE)
        m.mem_protect(0x10000, 0x2000, 7)
        m.mem_protect(0x50000, 4096, 7)
        m.mem_write(0x10000, mod)
        m.mem_write(0x20, pack(0x80, 0x5000))
        m.mem_write(0x50080, bytes.fromhex("50b020e62058cf"))
        m.reg_write(UC_X86_REG_EFLAGS, 2)
        m.reg_write(UC_X86_REG_SS, 0x6000)
        m.reg_write(UC_X86_REG_DS, 0x1000)
        m.reg_write(UC_X86_REG_ES, 0x1000)
        self.status = self.tick = 0
        self.sel = None
        self.io = []
        self.timer = []
        self.ends = []
        self.key = k
        m.hook_add(uc.UC_HOOK_INSN, self.out, None, 1, 0, UC_X86_INS_OUT)
        h = m.hook_add(uc.UC_HOOK_INSN, self.inp, None, 1, 0, UC_X86_INS_IN)
        # Probe the emulated OPL2 and install the IRQ0 handler.
        self.cmd(255, 0)
        self.cold = len(self.io)
        m.hook_del(h)
        self.irq = struct.unpack("<HH", m.mem_read(0x20, 4))
        assert (
            self.irq == (0x1507 + off, 0x1000)
            and self.timer == [54, 104, 66]
            and self.byte(0x5E2) == 2
        ), (self.irq, self.timer, self.byte(0x5E2))
        m.hook_add(uc.UC_HOOK_CODE, self.end, None, 0x10C08 + off, 0x10C08 + off)

    def end(self, m, p, n, _):
        self.ends.append(
            (self.tick, len(self.io), self.word(0x5BA) // 2, self.word(0x59C))
        )

    def byte(self, a):
        return self.u.mem_read(0x10000 + self.off + a, 1)[0]

    def word(self, a):
        return u16(self.u.mem_read(0x10000 + self.off + a, 2), 0)

    def inp(self, m, p, n, _):
        return self.status if p == 0x388 else 0

    def out(self, m, p, n, v, _):
        assert n == 1
        if p == 0x388:
            assert self.sel is None
            self.sel = v
        elif p == 0x389:
            assert self.sel is not None
            if self.sel == 4:
                self.status = 192 if v == 33 else 0
            self.io.append((self.tick, self.sel, v))
            self.sel = None
        elif p in (0x43, 0x40):
            self.timer.append(v)
        # The driver acknowledges the interrupt after all writes in the tick.
        elif p == 0x20:
            assert v == 32
            self.tick += 1
        elif p != 0x226:
            raise ValueError((hex(p), v))

    def go(self, segment, offset, limit):
        m = self.u
        m.reg_write(UC_X86_REG_CS, segment)
        m.emu_start(segment * 16 + offset, 0x50000, count=limit)
        assert (m.reg_read(UC_X86_REG_CS), m.reg_read(UC_X86_REG_IP)) == (0x5000, 0), (
            hex(m.reg_read(UC_X86_REG_CS)),
            hex(m.reg_read(UC_X86_REG_IP)),
            self.tick,
            len(self.io),
        )

    def cmd(self, fn, mode):
        m = self.u
        m.reg_write(UC_X86_REG_SP, 0xFF00)
        m.mem_write(0x6FF00, pack(0, 0x5000, fn, mode, 0, 0x3000))
        self.go(0x1000, 0x6DD + self.off, 900000)

    def play(self, reps=0):
        m = self.u
        m.mem_write(0x30000, self.source)
        self.cmd(1, int(bool(reps)))
        self.setup = len(self.io)
        assert self.byte(0x597) == 1
        # Call IRQ0 until the stop flag clears or the loop counter passes reps.
        test = (
            b"\x83\x3e" + pack(0x5C7 + self.off) + bytes([reps + 1])
            if reps
            else b"\x80\x3e" + pack(0x597 + self.off) + b"\x00"
        )
        m.mem_write(
            0x50100, b"\x9c\x9a" + pack(*self.irq) + test + b"\x75\xf3\xe9\xf0\xfe"
        )
        m.reg_write(UC_X86_REG_DS, 0x1000)
        self.go(0x5000, 0x100, 40000000 * max(1, reps))
        assert self.sel is None and self.timer == [54, 104, 66]
        return self


def encode(reg, stop, loop_at=None, gain=0):
    data = bytearray(256)
    data[:4] = b"Vgm "

    def set32(x, v):
        struct.pack_into("<I", data, x, v)

    set32(8, 0x171)
    set32(0x34, len(data) - 0x34)
    set32(0x50, 3579545)
    data[0x7C] = gain & 255
    t = 0

    def wait(target):
        nonlocal t
        if target < t:
            raise ValueError((target, t))
        while target > t:
            x = min(65535, target - t)
            data.extend(bytes([0x6F + x]) if x <= 16 else b"\x61" + pack(x))
            t += x

    for i, (at, r, v) in enumerate(reg):
        wait(at)
        if i == loop_at:
            set32(0x1C, len(data) - 0x1C)
            set32(0x20, stop - t)
        data.extend((0x5A, r, v))
    wait(stop)
    data.append(0x66)
    set32(0x18, stop)
    set32(4, len(data) - 4)
    return bytes(data)


def tag(b, h):
    assert len(h) == 11 and b.find(b"Gd3 ") == -1
    g = ("\0".join(h) + "\0").encode("utf-16le")
    c = bytearray(b + b"Gd3 " + struct.pack("<II", 0x100, len(g)) + g)
    struct.pack_into("<I", c, 4, len(c) - 4)
    struct.pack_into("<I", c, 20, len(b) - 20)
    return bytes(c)


def sample(tick):
    return (tick * 17000 * 12 * 44100 + 7159090) // 14318180


# Source digests bind each resource to the game version used for this pack.
# For one-shot cues the second number is the end frame after the OPL release.
sources = {
    "SS": ("0f36ee752520e9e2f3d95fdd0a734598cb6826e1c392311e6c017799f1d6f738", 591772),
    "A": ("6d01e2e98e6a53218b1c629fa3a520593335e50e5327e6546fb94d0be6ae67d0", 5102018),
    "B": ("065b25a6c9747dd17deb08c9031c8a1f80018c60210220593bbfcf7e22045d55", 5493109),
    "C": ("3b2a3e5a94196e63a5d09a2bb6641190352f1fc3806b6273b470e521402ae969", 5840294),
    "D": ("397ac279575449bf4e2adc37bddfb11726c0d359739b1574e7fcee6255217468", 4233742),
    "E": ("6655d39c2a6e5333179bfc8f250e15b9dfb8aa3adf8a9e7a22d1cfcd85751f80", 5671904),
    "F": ("03cee81e4cafbef4ff5de5a54ca6f37420e6a4a8aa874286115cec5647fe1b23", 4838123),
    "G": ("fe15c453f31662ee173cfeba257294cd70baec86f571beed440de7c476aa3f42", 3962924),
    "H": ("56ca0325e10dbe9358e8a084bd4d0c197d3fcd2a58bdfd8ec5a4f06b585ddc49", 3408695),
    "L": ("d1c06abdfd9c61b8864fac2074214ebf4a13395b2efe9aef0e9af1c236215686", 0),
    "M": ("a85ff82dcd727d2b7c65994eb58f2003fa07c1d6085ee4a36fd53430839d91b2", 0),
    "N": ("7228f8c44271f136bd4c6cda189428f2d25bb53e231c3952725a40d1f578d151", 0),
    "O": ("73d9f63386345d008de67bf2f800e3d6d98a64afefa91b3f3cec191561d50f43", 0),
    "P": ("917bc586a712849b03d7e1558a7ba0010d8d3fc20587564b2dd9f26775d9db6e", 1183145),
    "Q": ("33dc3cf6caf06371aa0f59b10999a4766e62b0da4a56ce3baa0ddc2bf1624d4e", 0),
    "R": ("2036a6c563cc5abe81061775117d129036d59fed2d2f87f18e919fdd89f6056d", 487494),
    "S": ("051e2646104e69829d79b871113b56a08de92a19dc63cb4b42fb57ad53fbe34c", 822308),
    "T": ("ea1d1d1dcecf47513700053a54b7035e914c82732619abb8820141b0cb95e164", 0),
    "U": ("2e110ce1e96524e66a304f6e143e8e7fd711d7352f495d4f13199a98e36f936f", 0),
    "V": ("205845bdc9856581e49e57be2bd76ae2421289ea82779e9bfb307ef3bc7eea68", 2495118),
    "W": ("db27ec4fdd62095a6a45d65ccf8b03f8469fbd33feac36c5cfa12633a595e972", 0),
    "X": ("c5b335dbd3e115062008a89bcfe93668cbe8531b856c39ac36c399b110958d0a", 189073),
    "Y": ("6322a514f2290a6759d93c8b29565873ddbc744ebb5277005c64ec9ab5261644", 76714),
    "Z": ("f6992e4f220e42b060f750711fa7ae4a54e778c41bffb593cc76df2a3c8daf48", 0),
}


def capture(k, mod, source, stop):
    d = Driver(k, mod, source).play()
    reg = d.io
    lp = None
    if not stop:
        # Return to the same phase in the four-tick delay cycle. Check two
        # whole periods including the write sequence at the loop seam.
        passes = 4 // math.gcd(4, d.ends[0][2])
        m = Driver(k, mod, source).play(1 + 2 * passes)
        steps = [(t, q) for t, ix, q, b in m.ends]
        assert m.io[: len(reg)] == reg
        full = m.io
        periodTicks = steps[passes][0] - steps[0][0]
        period = sample(periodTicks)
        w = bisect.bisect_left(full, (d.tick + periodTicks,)) - len(reg)
        assert len(full) == len(reg) + 2 * w and full[len(reg) + w :] == [
            (t + periodTicks, r, v) for t, r, v in full[len(reg) : len(reg) + w]
        ]
        lp = len(reg)
        while lp > d.setup:
            t, a, b = full[lp - 1]
            if full[lp - 1 + w] != (t + periodTicks, a, b):
                break
            lp -= 1
        # Place loop at the first complete IRQ after the nonrepeating setup.
        while lp and full[lp][0] == full[lp - 1][0]:
            lp += 1
        reg = full[: lp + w]
        assert full[: lp + 2 * w] == reg + [
            (t + periodTicks, r, v) for t, r, v in reg[lp:]
        ]
        stop = sample(full[lp][0]) + period
    reg = [(sample(t), r, v) for t, r, v in reg]
    if lp is not None:
        replay = reg + [(t + period, r, v) for t, r, v in reg[lp:]]
        delta = max(abs(t - sample(x)) for (t, r, v), (x, a, b) in zip(replay, full))
        assert delta <= 1
    return encode(reg, stop, lp)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("game", type=Path)
    cli.add_argument("destination", type=Path)
    cli.add_argument("--track", type=int, choices=range(1, 25), metavar="1..24")
    args = cli.parse_args()
    if not __debug__:
        cli.error("Use Python without -O so driver checks run.")
    catalog = Path(__file__).with_name("catalog.json")
    tracks = json.loads(catalog.read_bytes())["Richman 2 (IBM PC, OPL2)"]["tracks"]
    selected = [tracks[args.track - 1]] if args.track else tracks
    files = [
        args.destination / Path(t["filename"]).with_suffix(".vgm") for t in selected
    ]
    if any(p.exists() for p in files):
        cli.error("An output file already exists.")
    modules = {n: module(args.game, n) for n in ("SS", "RUN")}
    args.destination.mkdir(parents=True, exist_ok=True)
    for path, entry in zip(files, selected):
        k = entry["id"].removeprefix("RICH")
        expected, stop = sources[k]
        if k == "SS":
            data = (args.game / "SS.MUS").read_bytes()[71:]
        else:
            data = (args.game / (entry["id"] + ".RIX")).read_bytes()
        if sha(data) != expected:
            raise ValueError(f"Unexpected music resource for {entry['id']}")
        vgm = capture(k, modules["SS" if k == "SS" else "RUN"], data, stop)
        tagged = tag(vgm, entry["gd3"])
        if sha(tagged) != entry["sha256"]:
            raise ValueError(f"Output differs for {path.name}")
        with path.open("xb") as stream:
            stream.write(tagged)
        print(path.name)


if __name__ == "__main__":
    main()
