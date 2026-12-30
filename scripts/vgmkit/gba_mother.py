"""Convert the original Japanese Mother 3 GSF playlist to YMZ280B and DMG."""

import gc
import gzip
import hashlib
import json
import struct
import subprocess
import tempfile
import textwrap
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

import gba
import gba_sappy as s
from gba_castlevania import boundaries, pitch_bank
from package_txt import song_list


GAME = "Mother 3"
HIGH_CLOCK = {"203", "232", "236", "244", "917"}
LIBRARY = "AGB-A3UJ-JPN.gsflib"
DRIVER = s.Driver("A3UJ", 0x0805825C, 2, False,
                  (0x0808F999, 0x0808FA1D, 0x0808FA11, 0))
IMAGE_SHA = "b4d84e011195b1e4bd4467b57fde2ff7337fc613545e18d0a59137031e88045e"
PLAYLIST_SHA = "97ae15bd018a2d2c0f4955713b0c642a0b2dd158de098e3c687337396c069aac"
MINI_SHA = "da509e95c9de00f6329b8b9f2d3a3154482800955c8b51e84215cafe63e01b1d"


class MotherPlayer(s.Player):
    def _run(self, addr, arg=0):
        if addr:
            return super()._run(addr, arg)
        # VBlank only changes which DMA output block is filled. The library
        # provides no usable standalone VSync entry. Keep its ring position.
        slot = self.cpu.mem_read(self.info + 4, 1)[0]
        if slot <= 1:
            slot = self.cpu.mem_read(self.info + 11, 1)[0] + 1
        self.cpu.mem_write(self.info + 4, bytes([slot - 1]))


@lru_cache(maxsize=1)
def library(lib):
    addr, rom, _ = s.read_gsf(lib)
    if addr != s.ROM or hashlib.sha256(rom).hexdigest() != IMAGE_SHA:
        raise ValueError("Expected the original Mother 3 GSF library without the HQ mixing patch")
    return rom


def tracks(folder):
    lib = folder / LIBRARY
    library(lib)
    playlist = (folder / "!playlist.m3u").read_bytes()
    if hashlib.sha256(playlist).hexdigest() != PLAYLIST_SHA:
        raise ValueError("Expected the unmodified A3UJ playlist")
    titles = json.loads(Path(__file__).with_name("mother_titles.json").read_text("utf8"))
    digest = hashlib.sha256()
    tasks = []
    for name in playlist.decode("ascii").splitlines():
        f = folder / name
        digest.update(f.read_bytes())
        song, tags = s.read_song(f, DRIVER, LIBRARY)
        tasks.append((lib, f.stem, song, tags, titles.pop(f.stem[:3])))
    if digest.hexdigest() != MINI_SHA or titles:
        raise ValueError("Expected all original A3UJ miniGSF files in order")
    return tasks


def high_notes(rom, data):
    """Keep 917's very high instances of one loop below a 122 MHz YMZ clock."""
    # Two note pitches step through 378,004 and 635,725 samples per second.
    # The faster one can overrun the buffer in libvgm at 44.1 kHz. Both the
    # attack and loop have exact multiples of four samples. Average each
    # group in signed PCM, then use a quarter of the original phase advance.
    addr = 0x083C67E0
    pcm, loop, hz = s.wave(rom, addr)
    if loop is None or loop % 4 or len(pcm) % 4:
        raise ValueError("Unexpected A3UJ high-note loop")
    small = bytes(round(sum(group) / 4) & 255 for group in struct.iter_unpack("4b", pcm))
    header = struct.pack("<HHIII", 0, 0x4000, round(hz * 256), loop // 4, len(small))
    events, high = [], set()
    for frame, ch, start, step, left, right in data["pcm"]:
        if start >= 0:
            high.discard(ch)
        if start == addr and step * data["rate"] / (1 << 23) > 350_000:
            start = s.ROM + len(rom)
            high.add(ch)
        events.append((frame, ch, start, step / 4 if ch in high else step, left, right))
    return rom + header + small, dict(data, pcm=events)


def convert(task):
    lib, stem, song, tags, ja = task
    return convert_song(library(lib), stem, song, tags, ja)


def convert_song(rom, stem, song, tags, ja):
    seconds = s.duration(tags)
    # The 16-second Heartbeat tag ends before its 1,800-frame cycle.
    span = 84 if song == 1939 else seconds * 1.06 + 2
    try:
        data = s.trace(DRIVER, rom, song, span,
                       stop_on_idle=True, player_type=MotherPlayer)
        try:
            if song == 1024:
                # A very short cycle (105 or 106 frames) below the generic
                # detector's threshold. Let the first two chords release.
                starts = [t for t, _, a, *_ in data["pcm"] if a > 0]
                if starts[:15] != [0]*3 + [106]*3 + [212]*3 + [318]*3 + [424]*3:
                    raise RuntimeError("Unexpected Present Box 1 timing")
                start, end = 212, 318
            else:
                start, end = boundaries("A3UJ", song, data)
        except ValueError:
            # Some files time a single pass. Ask the driver to continue until
            # its loop can be matched, or until the last voice goes idle.
            data = s.trace(DRIVER, rom, song, seconds * 2.25 + 10,
                           stop_on_idle=True, player_type=MotherPlayer)
            start, end = boundaries("A3UJ", song, data)
        # These arrangements also trigger very fast samples, so a higher
        # YMZ clock sets the available pitch resolution for all other voices.
        if stem.startswith("917"):
            rom, data = high_notes(rom, data)
        bank, adjusted = pitch_bank(rom, data, end, adapt_clock=stem[:3] in HIGH_CLOCK)
        packed, report = gba.encode(bank, adjusted, tags, bounds=(start, end))
        if report["clipped_rates"] or report["warnings"]:
            raise ValueError("Unrepresentable A3UJ events in " + stem)
        return stem, song, tags["title"], ja, packed, report["ymz_chips"]
    finally:
        gc.collect()


def notes(songs):
    lines = [
        "*" * 47,
        "* VGM music package                           *",
        "* http://vgmrips.net/                         *",
        "*" * 47,
        "Game name:           Mother 3",
        "System:              Nintendo Game Boy Advance",
        "Sound hardware:      Dual YMZ280B, Game Boy DMG",
        "",
        "Music author:        Shogo Sakai",
        "Game developer:      Brownie Brown, HAL Laboratory",
        "Game publisher:      Nintendo",
        "Game release date:   2006-04-20 (Japan)",
        "",
        "Package created by:  denjhang",
        "Package version:     1.00",
        "",
        "Music in GSF playlist order",
        *song_list(songs), "", "", "Notes:", "",
    ]
    for paragraph in [
        "Original Japanese GSF set by UNKNOWNFILE, tagged by Blitz Lunar and ugetab. "
        "The image shows the Japanese title screen.",
        "The first 250 entries follow the Sound Player. Tracks 901 to 926 are the "
        "extra selections from the GSF playlist, with editorial Japanese titles.",
        "The original driver schedules up to twelve PCM voices. YMZ280B plays the "
        "source waveforms, retaining the instrument loops. Low notes use integer "
        "interpolation for finer tuning. Game Boy DMG plays the PSG voices.",
        "Use a player supporting dual YMZ280B. Analog filtering and the GBA output "
        "mixer are omitted.",
    ]:
        lines.extend(textwrap.wrap(paragraph, 47) + [""])
    return "\r\n".join(lines).encode("ascii")


def adjust_gain(raw, chips):
    # The dual-YMZ playback path attenuates each chip by 6 dB. Use the
    # remaining measured headroom uniformly across the PCM arrangements.
    if chips:
        raw[0x7C] = (raw[0x7C] + 20 + 32 * (chips - 1)) & 255


def package(results, cover, tag, *, game=GAME, text=notes):
    files, songs = {}, []
    for stem, song, title, ja, packed, chips in results:
        raw = bytearray(gzip.decompress(packed))
        adjust_gain(raw, chips)
        gd3 = 20 + struct.unpack_from("<I", raw, 20)[0]
        comment = f"A3UJ song {song}. Original MP2K instrument conversion."
        if game != GAME:
            comment += " Additional HQ set selection. Original mixer code. Editorial Japanese title."
        elif stem.startswith("9"):
            comment += " Additional GSF selection. Editorial Japanese title."
        fields = [title, ja, GAME, "MOTHER3", "Nintendo Game Boy Advance",
                  "ゲームボーイアドバンス", "Shogo Sakai", "酒井省吾",
                  "2006-04-20", "denjhang", comment]
        vgm = tag(raw[:gd3], fields)
        files[stem + ".vgm"] = vgm
        songs.append((stem[:3] + " " + title + ".vgz", vgm))
    files[game + ".m3u"] = "".join(name + "\r\n" for name in files).encode("ascii")
    files[game + ".txt"] = text(songs)
    files[game + ".png"] = cover
    return {game: files}


def build(source, covers, tag, jobs):
    if not 1 <= jobs <= 32:
        raise ValueError("--jobs must be between 1 and 32")
    if source.is_dir() and not (source / LIBRARY).is_file():
        matches = list(source.glob("Mother 3 (2006-04-20)*.7z"))
        if len(matches) != 1:
            raise ValueError("Expected one original Mother 3 archive")
        source = matches[0]
    cover = (covers / "A3UJ.png").read_bytes()
    with tempfile.TemporaryDirectory() as temp:
        folder = source
        if source.is_file():
            folder = Path(temp)
            try:
                subprocess.run(["tar", "-xf", str(source.resolve()), "-C", temp,
                                LIBRARY, "!playlist.m3u", "*.minigsf"], check=True)
            except (OSError, subprocess.CalledProcessError) as exc:
                raise ValueError("Cannot unpack Mother 3 GSF archive") from exc
        tasks = tracks(folder)
        if jobs == 1:
            return package(map(convert, tasks), cover, tag)
        with ProcessPoolExecutor(jobs) as pool:
            return package(pool.map(convert, tasks), cover, tag)
