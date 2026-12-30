"""Export Swordcraft Story effects and voice banks from complete cartridge images."""

import gzip
import hashlib
import json
import struct
import zipfile
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import gba
import gba_sappy as sappy
import gba_voice
import package_txt
from ymz280 import YmzWriter


@dataclass(frozen=True)
class Image:
    driver: sappy.Driver
    table: int
    count: int
    voices: int
    menu: int = 0


# The GSF libraries have the other song slots cleared. Never run entry
# addresses from the full cartridges against a different revision.
IMAGES = {
    "cd775efe1c6594c1e46d204ee3c79ad34d8362f91f990d31db6701e1f5770b4d":
        Image(sappy.Driver("AB4J", 0, 0, False, (0x8069D2D, 0x8069DB1, 0x8069DA5, 0x80696D1)),
              0x73CCC, 243, 243),
    "eddcaaf0709ffe0228bbf9b74547fca83dac39bea8b68799ff3335912ca6746b":
        Image(sappy.Driver("BSKJ", 0, 0, True, (0x808CACD, 0x808CB51, 0x808CB45, 0x808C481)),
              0x970FC, 725, 400, 0x495CC4),
    "ef7ce45ff07af7ffaa86514fdba5908dda263ac5ae8439f33f5e8fa1ffe5b431":
        Image(sappy.Driver("B3CJ", 0, 0, True, (0x80B7719, 0x80B779D, 0x80B7791, 0x80B70CD)),
              0xC62D0, 1829, 1000, 0xBCC598),
}


def read_image(path):
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as archive:
            files = [i for i in archive.infolist() if i.filename.lower().endswith(".gba")]
            if len(files) != 1 or files[0].file_size > 32 * 1024**2:
                raise ValueError("Expected a single GBA cartridge in ZIP")
            rom = archive.read(files[0])
    else:
        if path.stat().st_size > 32 * 1024**2:
            raise ValueError("GBA image too large")
        rom = path.read_bytes()
    digest = hashlib.sha256(rom).hexdigest()
    if digest not in IMAGES:
        raise ValueError("Unsupported GBA cartridge SHA-256 " + digest)
    return IMAGES[digest], rom


def banks(image, rom):
    """Separate ordinary songs, effects and single-instrument voice entries."""
    effects, voices = [], {}
    for number in range(100, image.count):
        addr, player, _ = struct.unpack_from("<IHH", rom, image.table + 8 * number)
        header = addr - sappy.ROM
        # B3CJ song 999 is a stream player for the separate ADPCM archive.
        if not player or not rom[header] or number == 999:
            continue
        if number < image.voices:
            effects.append(number)
            continue
        bank, track = struct.unpack_from("<II", rom, header + 4)
        track -= sappy.ROM
        if rom[header] != 1 or rom[track + 4] != 0xBD:
            raise ValueError(f"Unknown voice program {number}")
        tone = bank - sappy.ROM + 12 * rom[track + 5]
        if rom[tone] == 1:
            # Four audible PSG tones in the voice ID range have no speech.
            effects.append(number)
            continue
        address, = struct.unpack_from("<I", rom, tone + 4)
        pcm, loop, rate = sappy.wave(rom, address)
        if rom[tone] != 8 or loop is not None or rate != gba_voice.SAMPLE_RATE:
            raise ValueError(f"Unexpected voice instrument {number}")
        voices[number] = pcm
    return effects, voices


@dataclass
class Clip:
    number: int
    en: str
    ja: str
    raw: bytes
    notes: str
    report: dict
    artist: tuple[str, str] = ("", "")


def voice_clip(number, en, ja, pcm, actor=("", "")):
    # Preserve the full source clip, even when its in-game envelope cuts
    # off the final block. One key-on plays it at exactly 15768 Hz.
    width = 2 if number >= 2000 else 1
    rate = gba_voice.SAMPLE_RATE
    writer = YmzWriter(rate * 768)
    writer.note_on(0, 0, pcm, None, rate, 0.75, 0.75, pcm16=width == 2)
    length = len(pcm) // width
    ticks = round(length * 44100 / rate) + 1764
    # The external bank peaks near -12 dBFS. Match it without changing any samples.
    raw = writer.finish(ticks, gain_db=12 if width == 2 else 0)
    source = "Decoded ADPCM to PCM16" if width == 2 else "Original WaveData PCM8"
    return Clip(number, en, ja, raw, source + " on YMZ280B at 15768 Hz.",
                dict(ticks=ticks, sample_rate=rate, samples=length, bits=width*8), actor)


def dialogue(image, rom, samples):
    groups = json.loads(Path(__file__).with_name("gba_cast.json").read_text("utf8"))
    cast = groups[image.driver.code]
    total = sum(row[2] for row in cast)
    ids = struct.unpack_from(f"<{total}H", rom, image.menu)
    clips = dict(samples)
    if image.driver.code == "B3CJ":
        clips.update(gba_voice.decode_voices(rom))
    extra = {1254} if image.driver.code == "B3CJ" else set()
    if len(set(ids)) != total or set(ids) != clips.keys() - extra:
        raise ValueError("Sound Mode and voice banks disagree")
    order = iter(ids)
    for en, ja, count, actor, actor_ja in cast:
        for n in range(1, count + 1):
            key = next(order)
            yield voice_clip(key, f"{en} - Voice {n:02} ({key})", f"{ja} ボイス{n:02}（{key}）",
                             clips[key], (actor, actor_ja))
    for key in sorted(extra):
        yield voice_clip(key, f"Unlisted Voice ({key})", f"未収録ボイス（{key}）", clips[key])


def effect_name(number, info):
    """Use audible channel types and articulation, without guessing gameplay events."""
    p1, p2, wave, noise = info["psg_triggers"]
    pulse = p1 + p2
    keys = info["pcm_key_ons"]
    short = info["ticks"] < 44100 // 3
    if number >= 1000:
        return "Unlisted Pulse Tone", "未収録パルス音"
    if wave:
        return "Wavetable Layers", "波形メモリ合成音"
    if keys:
        if pulse and noise:
            return "Sample, Pulse and Noise", "サンプル・パルス・ノイズ"
        if pulse:
            return "Sample and Pulse", "サンプルとパルス"
        if noise:
            return "Sample and Noise", "サンプルとノイズ"
        if info["peak_pcm"] > 1:
            return "Layered Samples", "重ねたサンプル"
        if keys > 1:
            return "Sample Sequence", "連続サンプル"
        if short:
            return "Short Sample Hit", "短いサンプル音"
        return "Sampled Effect", "サンプル音"
    if noise and pulse:
        return "Pulse and Noise", "パルスとノイズ"
    if noise:
        return ("Noise Burst", "短いノイズ") if short else ("Noise Effect", "ノイズ音")
    if p1 and p2:
        return "Dual Pulse", "二重パルス"
    if pulse > 1:
        return "Pulse Sequence", "連続パルス"
    return ("Pulse Blip", "短いパルス") if short else ("Pulse Tone", "パルス音")


# Frame boundaries confirmed from the sequence and PSG writes. The short
# loops repeat every 6 / 2 frames. Include several repetitions per VGM pass.
LOOPS = {139: (10, 130), 146: (411, 2312), 225: (128, 188)}


def parts(code, number, data):
    if code == "AB4J":
        if number in LOOPS:
            yield data, LOOPS[number], ""
            return
        if number == 181:
            # Pulse and noise repeat independently at 236 and 254 frames.
            # A combined loop would last 29972 frames.
            yield data, (None, 526), "Two noise cycles with the original pulse track."
            return
        if number == 117:
            # After almost 25 seconds of rest the sequence plays a second
            # phrase. Keep the driver's PSG initialization for both clips.
            yield data, (None, 153), ""
            stores = list(data["psg"][:14])
            stores.extend((t-1632, *event) for t, *event in data["psg"] if t >= 1632)
            yield dict(data, psg=stores), (None, stores[-1][0]+3), "Second phrase after the long rest."
            return
    if data["positions"][-1]:
        raise ValueError(f"Effect {number} did not finish")
    # Some envelopes reach zero a second before key-off. Keep the final
    # audible transition and allow for a natural PCM stop in the next block.
    last = data["psg"][-1][0]
    live = set()
    for t, ch, addr, _, left, right in data["pcm"]:
        if ch in live or left or right:
            last = max(t, last)
        if addr and (left or right):
            live.add(ch)
        else:
            live.discard(ch)
    yield data, (None, last + 3), ""


def effect(image, rom, number):
    code = image.driver.code
    limit = 40 if code == "AB4J" and number in (117, 146) else 12
    data = sappy.trace(image.driver, rom, number, limit, stop_on_idle=True)
    for fragment, bounds, note in parts(code, number, data):
        vgz, report = gba.encode(rom, fragment, {"game": code}, bounds=bounds)
        if report["clipped_rates"] or report["warnings"]:
            raise ValueError(f"Unexpected chip conversion issue in {code} {number}")
        en, ja = effect_name(number, report)
        yield Clip(number, en, ja, gzip.decompress(vgz), note, report)


def _batch(task):
    image, rom, numbers = task
    return [x for number in numbers for x in effect(image, rom, number)]


def effects(image, rom, numbers, jobs):
    if jobs == 1:
        return _batch((image, rom, numbers))
    # Send the image only once to each worker and restore the source order.
    tasks = [(image, rom, numbers[i::jobs]) for i in range(jobs)]
    with ProcessPoolExecutor(jobs) as pool:
        chunks = pool.map(_batch, tasks)
        return sorted((x for batch in chunks for x in batch), key=lambda x: x.number)


def package(entry, clips, speech, cover, tag):
    tracks = {x["id"]: x["gd3"] for x in entry["tracks"]}
    code = entry["code"]
    base = entry["tracks"][0]["gd3"]
    kind = "Voices" if speech else "Sound Effects"
    name = f"{base[2]} ({kind})"
    game_ja = base[3] + ("（ボイス）" if speech else "（効果音）")
    files, songs = {}, []
    for n, clip in enumerate(clips, 1):
        key = clip.number
        en, ja, note = clip.en, clip.ja, clip.notes
        artist = clip.artist
        if not speech:
            artist = (("Hitoshi Okamoto", "岡本仁志") if code == "BSKJ"
                      else ("Pure Sound", "ピュアサウンド"))
            if key in tracks:
                en, ja = tracks[key][:2]
                artist = tracks[key][6:8]
            if code == "AB4J" and key == 117 and note:
                en, ja = "Delayed Phrase", "後半フレーズ"
                artist = ["", ""]
            en, ja = f"SE {key} - {en}", f"効果音 {key}　{ja}"
            hardware = []
            if clip.report["ymz_chips"]:
                hardware.append("YMZ280B")
            if any(clip.report["psg_triggers"]):
                hardware.append("Game Boy DMG")
            note = ("MP2K on " + " + ".join(hardware) + ". " + note).rstrip()
        fields = [en, ja, name, game_ja, *base[4:6], *artist, *base[8:10], f"{code} ID {key}. {note}"]
        gd3 = 20 + struct.unpack_from("<I", clip.raw, 20)[0]
        raw = tag(clip.raw[:gd3], fields)
        stem = f"{n:03} {en}"
        files[stem + ".vgm"] = raw
        songs.append((stem, raw))
    files[name + ".m3u"] = "".join(stem + ".vgm\r\n" for stem, _ in songs).encode("ascii")
    files[name + ".txt"] = package_txt.gba_effects(code, base[2], base[8], kind, songs)
    files[name + ".png"] = cover
    return files
