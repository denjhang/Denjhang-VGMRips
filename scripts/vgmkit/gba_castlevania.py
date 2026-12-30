"""GSF to VGM for the three US MP2K Castlevania sets."""

import gc
import gzip
import hashlib
import json
import struct
import subprocess
import tempfile
import textwrap
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

import gba
import gba_sappy as s
from package_txt import song_list
from ymz280 import stretch


GAMES = {
    "ACHE": ("Castlevania - Harmony of Dissonance", "キャッスルヴァニア 白夜の協奏曲",
             "Castlevania - Byakuya no Concerto", "2002-06-06", "Tokyo"),
    "A2CE": ("Castlevania - Aria of Sorrow", "キャッスルヴァニア 暁月の円舞曲",
             "Castlevania - Akatsuki no Minuet", "2003-05-06", "Tokyo"),
    "AAME": ("Castlevania - Circle of the Moon", "悪魔城ドラキュラ Circle of the Moon",
             "Akumajou Dracula - Circle of the Moon", "2001-03-21", "Kobe"),
}
DRIVERS = {
    "4e062cc91730ad6e50f71e9a6e7f06834a3144fb6df08844a58f72f8ba5cb463":
        s.Driver("ACHE", 0x08000390, 4, True, (0x080BB4ED, 0x080BB561, 0x080BB551, 0x080BBC45)),
    "759d448f4c7a4f74a373699675c6cfa22b6d7b23cf30f9749cca27f578c48750":
        s.Driver("A2CE", 0x08000354, 2, True, (0x080D92F5, 0x080D9379, 0x080D936D, 0x080D8CA9)),
    "710a758dd885f7fbb5cabbf15ed7c262bc03cbdefc7b2246c1f5aa6d191f0ed4":
        s.Driver("AAME", 0x08000368, 4, False, (0x080C03A5, 0x080C0441, 0x080C0431, 0x080BFD7D)),
}
PLAYLISTS = {
    "ACHE": "3d59c75e89f71e0dce751ebe3bf02f37bf15d2c22194b4ee61b4e6a61e7d0719",
    "A2CE": "90f608bbc72357dbfef444422a353e7e75f3b070c78fda3fdc9e855642b9db39",
    "AAME": "875bc900185ac6d65ed99526a4298b6d5730b4541d6c15587e7a727342eed9cc",
}
AUTHORS = {
    "Michiru Yamane": "山根ミチル", "Soshiro Hokkai": "北海惣史郎", "Takashi Yoshida": "吉田孝志",
    "Sotaro Tojima": "戸島壮太郎", "Hiroshi Mitsuoka": "光岡博司",
}


class StreamPlayer(s.Player):
    """The selector's high half changes the MP2K rate for long samples."""

    def _run(self, addr, arg=0):
        if addr == self.start and arg >> 16:
            if arg not in self.overrides:
                raise ValueError("Unexpected MP2K sample rate override")
            from unicorn import UC_HOOK_MEM_READ

            def scanline(cpu, access, addr, size, value, user):
                cpu.mem_write(addr, bytes([0 if cpu.mem_read(addr, 1)[0] == 159 else 159]))

            h = self.cpu.hook_add(UC_HOOK_MEM_READ, scanline, begin=0x04000006, end=0x04000006)
            try:
                super()._run(self.sound_mode, arg & 0xF0000)
            finally:
                self.cpu.hook_del(h)
            arg &= 0xFFFF
        super()._run(addr, arg)


class HarmonyPlayer(StreamPlayer):
    start = 0x080BB561
    sound_mode = 0x080BC801
    overrides = (0xB0001, 0xB0002, 0xB0017)


class CirclePlayer(StreamPlayer):
    start = 0x080C0441
    sound_mode = 0x080C08D1
    overrides = (0xC0001, 0xC0002)

    def _bios(self, cpu, number, user):
        from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1
        src = cpu.reg_read(UC_ARM_REG_R0)
        dst = cpu.reg_read(UC_ARM_REG_R1)
        super()._bios(cpu, number, user)
        if src == 0x080BF7C8 and dst == 0x030041D0:
            if cpu.mem_read(dst + 0x70, 2) != b"\x43\x79":
                raise ValueError("Unexpected AAME SoundMainRAM")
            self.mixer = dst + 0x70


PLAYERS = {"ACHE": HarmonyPlayer, "AAME": CirclePlayer, "A2CE": s.Player}


@lru_cache(maxsize=2)
def library(path):
    addr, rom, _ = s.read_gsf(path)
    driver = DRIVERS.get(hashlib.sha256(rom).hexdigest())
    if driver is None or addr != s.ROM:
        raise ValueError("Unsupported Castlevania GSF revision")
    return driver, rom


def tracks(lib):
    driver, _ = library(lib)
    code = driver.code
    playlist = (lib.parent / "!playlist.m3u").read_bytes()
    if hashlib.sha256(playlist).hexdigest() != PLAYLISTS[code]:
        raise ValueError(f"Expected the original {code} GSF playlist")
    titles = json.loads(Path(__file__).with_name("castlevania_titles.json").read_text("utf8"))[code]
    for name in playlist.decode("ascii").splitlines():
        mini = lib.parent / name
        patch, tags = s.read_song(mini, driver, lib.name)
        song = patch & 0xFFFF
        overrides = getattr(PLAYERS[code], "overrides", ())
        expected = next((value for value in overrides if value & 65535 == song), song)
        number, title = mini.stem.split(" ", 1)
        if (patch != expected or tags["title"] != title or str(song) not in titles):
            raise ValueError(f"Unexpected song metadata in {name}")
        yield lib, patch, tags, number, titles.pop(str(song))
    if titles:
        raise ValueError(f"Incomplete {code} GSF set")


def boundaries(code, song, data):
    """Use the shared detector on two passes, ignoring imprecise GSF fade times."""
    states = data["positions"]
    if not states[-1]:
        return None, len(states)
    if code == "AAME" and song == 1:
        # Both voices restart on the same frame after a brief rest.
        starts = [t for t, ch, addr, *_ in data["pcm"] if ch == 0 and addr > 0]
        if starts[:2] != [0, 1920]:
            raise ValueError("Unexpected AAME Requiem loop")
        return 0, starts[1]
    if code == "AAME" and song in (2, 4, 5):
        # The intro and both one-shot stings can leave a waiting track active.
        return None, data["pcm"][-1][0] + 8
    history, periods = {}, Counter()
    for i, state in enumerate(states):
        if state and state in history and i - history[state] > 120:
            periods[i - history[state]] += 1
        history[state] = i
    if periods:
        period, count = periods.most_common(1)[0]
        first = next(i for i in range(len(states) - period)
                     if states[i] and states[i] == states[i + period])
        region = dict(data, positions=states[:first + 2 * period])
        start, end = gba.loop_frames(region)
        if start is not None:
            return start, end
        if count >= period // 10 and gba._same_attacks(region, first, period):
            return first + 1, first + 1 + period
    raise ValueError(f"Could not verify {code} loop for song {song}")


def reduce_loop(pcm, loop, divisor):
    """Reduce a high-register wave with an integral number of samples per cycle."""
    if loop is None or (len(pcm) - loop) % divisor:
        raise ValueError("Expected an aligned loop in ACHE")
    # Anchor the groups at the loop. Only the first attack group can be short.
    pad = -loop % divisor
    source = memoryview(pcm[:1] * pad + pcm).cast("b")
    wave = bytes(round(sum(source[i:i+divisor]) / divisor) & 255
                 for i in range(0, len(source), divisor))
    return wave, (loop + pad) // divisor


def pitch_bank(rom, data, end, *, adapt_clock=False, harmony=False):
    """Give slow voices more YMZ pitch steps, preserving original samples and loop locations."""
    unit = data["rate"] / (1 << 23)
    owner, limit, factors = {}, Counter(), {}
    for frame, ch, addr, step, _, _ in data["pcm"]:
        if frame >= end:
            break
        if addr > 0:
            owner[ch] = frame, ch
        if addr:
            limit[owner[ch]] = max(limit[owner[ch]], step)
    ceiling = max(44100, max(limit.values(), default=0) * unit) if adapt_clock else 44100
    if harmony:
        ceiling = 65536
    # Repack only referenced waves so the common MP2K writer can handle sample ends.
    waves, cache, events = bytearray(), {}, []
    for frame, ch, addr, step, left, right in data["pcm"]:
        if frame >= end:
            break
        if addr > 0:
            factor = 1
            high = limit[frame, ch] * unit
            if harmony and high > ceiling:
                # Two short cycles are divisible by three. The longer
                # 2864-byte cycle permits factors of two, four or eight.
                divisor = (3 if addr in (0x08370E44, 0x08370D94)
                           else next(n for n in (2, 4, 8) if high <= ceiling * n))
                factor = 1 / divisor
            while (factor >= 1 and step * unit * factor < 8300 * (ceiling / 44100)
                   and high * factor * 2 <= ceiling and factor < 16):
                factor *= 2
            key = addr, factor
            if key not in cache:
                pcm, loop, hz = s.wave(rom, addr)
                if factor < 1:
                    pcm, loop = reduce_loop(pcm, loop, divisor)
                else:
                    pcm, loop = stretch(pcm, loop, factor)
                cache[key] = s.ROM + len(waves)
                waves.extend(struct.pack("<HHIII", 0, 0 if loop is None else 0x4000,
                                         round(hz * 1024 * factor), loop or 0, len(pcm)))
                waves.extend(pcm)
            addr, factors[ch] = cache[key], factor
        events.append((frame, ch, addr, step * factors.get(ch, 1), left, right))
    return bytes(waves), dict(data, pcm=events)


def encode(code, song, rom, data, tags):
    start, end = boundaries(code, song, data)
    bank, adjusted = pitch_bank(rom, data, end, harmony=code == "ACHE")
    packed, report = gba.encode(bank, adjusted, tags, bounds=(start, end))
    if report["clipped_rates"] or report["warnings"]:
        raise ValueError(f"Unrepresentable events in {code} song {song}")
    raw = bytearray(gzip.decompress(packed))
    # libvgm halves the level of each YMZ in dual-chip files. Restore the
    # relative balance and use 6 dB of the measured headroom for both games.
    if code != "ACHE":
        raw[0x7C] = (raw[0x7C] + 32 * report["ymz_chips"]) & 255
    return raw[:20 + struct.unpack_from("<I", raw, 20)[0]], report


def convert(task):
    lib, patch, tags, number, ja = task
    driver, rom = library(lib)
    seconds = s.duration(tags) * 1.10 + 4 if driver.code == "ACHE" else s.duration(tags) * 1.07 + 3
    data = s.trace(driver, rom, patch, seconds, stop_on_idle=True, player_type=PLAYERS[driver.code])
    gc.collect()
    raw, _ = encode(driver.code, patch & 0xFFFF, rom, data, tags)
    return number, patch & 0xFFFF, tags, ja, raw


def notes(code, songs):
    game, _, title, date, studio = GAMES[code]
    aria = code == "A2CE"
    harmony = code == "ACHE"
    lines = [
        "*" * 47,
        "* VGM music package                           *",
        "* http://vgmrips.net/                         *",
        "*" * 47,
        "Game name:           " + game,
        "Japanese title:      " + title,
        "System:              Nintendo Game Boy Advance",
        "Sound hardware:      " + ("YMZ280B, Game Boy DMG" if aria or harmony else "Dual YMZ280B"),
        "",
        "Music and arranging: " + ("Soshiro Hokkai, Michiru Yamane" if harmony else
                                  "Michiru Yamane, Soshiro Hokkai," if aria else "Sotaro Tojima, Hiroshi Mitsuoka"),
        *(["                     Takashi Yoshida"] if aria else []),
        "Game developer:      KCE " + studio,
        "Game publisher:      Konami",
        "Game release date:   " + date + (" (USA)" if aria else " (Japan)"),
        "",
        "Package created by:  denjhang",
        "Package version:     1.00",
        "",
        "Music in GSF playlist order",
        *song_list(songs),
        "", "", "Notes:", "",
    ]
    paragraphs = [
        "US GSF set by " + ("CaitSith2" if aria else "loveemu") +
        ", tagged by " + ("Vkl" if harmony else "Turok217") + ". The image shows the US title screen.",
        "The original MP2K driver controls instrument playback. The YMZ280B uses signed "
        "sample data with the original loop points. Low notes use integer interpolation "
        "to improve pitch resolution. The GBA output filter and mixer reverb are omitted.",
    ]
    if harmony:
        paragraphs += [
            "The score combines up to five PCM voices with all four PSG channels. "
            "Title Back parts 1 and 2 and the credits use longer samples at the higher "
            "mixer rate specified by the GSF selector.",
            "For very high notes the sample and the playback step are reduced together "
            "by an integer factor that preserves the length of each loop in time.",
            "The original playlist skips 04 and retains the three 20 variants. "
            "The English titles and credits follow the supplied tags.",
        ]
    elif aria:
        paragraphs += [
            "The PCM instruments use their separate left and right levels before the game's "
            "mono mix. The original PSG channels play on the Game Boy DMG.",
            "The GSF set lists Purification and Ending separately. Track 30 omits the sound "
            "effect heard in track 17.",
        ]
    else:
        paragraphs += [
            "Tracks can use up to twelve PCM voices. Use a player with dual YMZ280B support.",
            "Tracks 01 and 02 already use long samples in the game. Their GSF patches "
            "select a higher mixer rate. Both use the stored samples directly.",
            "Credits refer to the GBA music and arrangements. Track 99 is an extra jingle "
            "from the GSF set. Its title is editorial.",
        ]
    for paragraph in paragraphs:
        lines.extend(textwrap.wrap(paragraph, 47) + [""])
    return "\r\n".join(lines).encode("ascii")


def package(code, results, cover, tag):
    game, jp, _, date, _ = GAMES[code]
    songs, files = [], {}
    for number, song, tags, ja, raw in results:
        en, artist = tags["title"], tags["artist"]
        comment = f"{code} song {song}. MP2K instrument conversion."
        if code == "ACHE" and song in (1, 2, 23):
            comment += " Original long samples with the GSF rate override."
        if code == "AAME":
            artist = "Hiroshi Mitsuoka" if song in (18, 19, 20) else "Sotaro Tojima"
            if song in (1, 2):
                comment += " Original long sample from the GSF library."
            if song == 4:
                en = "Unused Jingle"
                artist = "Sotaro Tojima, Hiroshi Mitsuoka"
                comment += " Editorial title. GBA arrangement credit is collective."
        names = "、".join(AUTHORS[a] for a in artist.split(", "))
        fields = [en, ja, game, jp, "Nintendo Game Boy Advance", "ゲームボーイアドバンス",
                  artist, names, date, "denjhang", comment]
        vgm = tag(raw, fields)
        stem = number + " " + en
        files[stem + ".vgm"] = vgm
        songs.append((stem + ".vgz", vgm))
    files[game + ".m3u"] = "".join(name + "\r\n" for name in files).encode("ascii")
    files[game + ".txt"] = notes(code, songs)
    files[game + ".png"] = cover
    return files


def build(source, covers, tag, jobs):
    if not 1 <= jobs <= 32:
        raise ValueError("--jobs must be between 1 and 32")
    sources = [source]
    if source.is_dir() and not any(source.glob("*.gsflib")):
        sources = [p for game, *_ in GAMES.values() for p in source.glob(game + "*.7z")]
    outputs = {}
    for src in sources:
        with tempfile.TemporaryDirectory() as temp:
            folder = src
            if src.is_file():
                folder = Path(temp)
                try:
                    subprocess.run(["tar", "-xf", str(src.resolve()), "-C", temp,
                                    "*.gsflib", "!playlist.m3u", "*.minigsf"], check=True)
                except (OSError, subprocess.CalledProcessError) as exc:
                    raise ValueError("Cannot unpack Castlevania GSF archive") from exc
            libs = list(folder.glob("*.gsflib"))
            if len(libs) != 1:
                raise ValueError("Expected a single Castlevania GSF library")
            lib = libs[0]
            code = library(lib)[0].code
            name = GAMES[code][0]
            if name in outputs:
                raise ValueError("Duplicate Castlevania GSF set")
            tasks = list(tracks(lib))
            cover = (covers / (code + ".png")).read_bytes()
            if jobs == 1:
                outputs[name] = package(code, map(convert, tasks), cover, tag)
            else:
                with ProcessPoolExecutor(jobs) as pool:
                    outputs[name] = package(code, pool.map(convert, tasks), cover, tag)
    if not outputs:
        raise ValueError("Expected a Castlevania GSF set")
    return outputs
