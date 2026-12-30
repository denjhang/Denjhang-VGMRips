"""Replay the two Japanese and US MP2K libraries in the tagged FFTA GSF set."""

import gc
import gzip
import hashlib
import struct
import subprocess
import tempfile
import textwrap
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

import gba
import package_txt
from gba_sappy import Driver, FPS, Player, ROM, duration, read_gsf, read_song, trace
from gba_sting import bounds


GAME = "Final Fantasy Tactics Advance"
PLAYLIST = "2ccd0ca5b6d96e0cab85c858f03136a6e909f4afa197aa53fd5e0e867afdd9f9"
PATCHES = "de40d400945c0d012c39322405f8f5e5a45273d0dceb317bfd0ca1db1527cd85"
LIBRARIES = {
    "AFXE": "2f6f9824a3de247a939ae30400fe94cf2168a9978d32f064e42ebf8555e98d74",
    "AFXJ": "9c7e88906b7e3e2adf7b9029a225a764828d355b6307b5e8b2164abdd388a125",
}
DRIVERS = {
    "AFXE": Driver("AFXE", 0x080002B4, 1, True,
                   (0x0814513D, 0x081451C1, 0x081451B5, 0x08144AF1)),
    "AFXJ": Driver("AFXJ", 0x089BB5C4, 2, True,
                   (0x08139789, 0x0813980D, 0x08139801, 0x0813913D)),
}
AUTHORS = {
    "Nobuo Uematsu": "植松伸夫",
    "Hitoshi Sakimoto": "崎元仁",
    "Ayako Saso": "佐宗綾子",
    "Kaori Ohkoshi": "大越香里",
}
# The supplied playlist keeps its own order (01-42, 90-94). Japanese
# descriptions are editorial translations of the accompanying English tags.
TITLES = (
    (42, "メインテーマ"), (24, "校庭に舞う雪"), (33, "種族を超えた仲間たち"),
    (20, "魔獣牧場"), (17, "クリスタル"), (25, "隠せない不安"),
    (36, "琥珀色の谷で"), (6, "勝利の鐘"), (15, "酒場にて"),
    (12, "異世界イヴァリース"), (10, "エンゲージ"), (0, "仲間を集めて"),
    (11, "イヴァリースを歩く"), (4, "希望の風"), (14, "教えてモンブラン"),
    (9, "傷ついた仲間"), (39, "不屈の心"), (2, "得られた成果"),
    (28, "マーシュ"), (37, "苦しい戦い"), (5, "退却の知らせ"),
    (7, "敗北の眠り"), (21, "牢獄"), (40, "壁を乗り越えて"),
    (3, "力尽きた者たち"), (29, "ミュート"), (35, "希望のための戦い"),
    (8, "レベルアップ"), (22, "ロウカード"), (30, "リッツ"),
    (19, "不思議なお店"), (34, "ともに目指す道"), (16, "解放の風"),
    (27, "迷い"), (23, "ジャッジ"), (38, "荒野の向こうへ"),
    (26, "動き始めた世界"), (41, "避けられぬ運命"), (45, "化身"),
    (31, "消えゆく世界"), (32, "帰るべき場所"), (47, "かなえられた夢のかけら"),
    (48, "変わりゆく世界"), (49, "データ画面"), (13, "曲名不明１"),
    (43, "曲名不明２"), (44, "曲名不明３"),
)


class FftaPlayer(Player):
    def __init__(self, driver, rom, song):
        super().__init__(driver, rom, song)
        # SoundInit ends on line 159. On these two builds the mixer compares
        # VCOUNT with a deadline set by SoundMain. Lines below 160 wrap to
        # the next frame inside the mixer, so start at the actual VBlank.
        self.cpu.mem_write(0x04000006, b"\xa0\x00")


@lru_cache(maxsize=1)
def library(lib, code):
    address, rom, _ = read_gsf(lib)
    if address != ROM or hashlib.sha256(rom).hexdigest() != LIBRARIES[code]:
        raise ValueError(f"Unexpected {code} library")
    return rom


def tracks(folder):
    m3u = (folder / "!playlist.m3u").read_bytes()
    if hashlib.sha256(m3u).hexdigest() != PLAYLIST:
        raise ValueError("Unexpected FFTA playlist")
    files = [folder / name for name in m3u.decode("ascii").splitlines()]
    if hashlib.sha256(b"".join(f.read_bytes() for f in sorted(files))).hexdigest() != PATCHES:
        raise ValueError("Altered FFTA miniGSF patches or tags")
    for mini, (expected, ja) in zip(files, TITLES, strict=True):
        code = "AFXJ" if expected in (43, 44) else "AFXE"
        lib = folder / ("AGB-AFXJ-JPN.gsflib" if code == "AFXJ" else "AGB-AFXE-USA.gsflib")
        song, tags = read_song(mini, DRIVERS[code], lib.name)
        if song != expected or tags["title"] != mini.stem[3:] or tags["game"] != GAME:
            raise ValueError(f"Unexpected song ID or title in {mini.name}")
        yield lib, code, song, tags, mini.stem, ja


def capture(rom, code, song, tags):
    # Crystal has a one-pass length tag, unlike the other looping pieces.
    seconds = 280 if song == 17 else duration(tags) * 1.1 + 8
    return trace(DRIVERS[code], rom, song, seconds, stop_on_idle=True, player_type=FftaPlayer)


def limits(data, tags):
    if tags["fade"] != "1":
        return bounds(data, False)
    # Some fanfares run silent rests for many seconds after all voices
    # have released. Keep any tail that extends beyond the tagged length.
    last = max([0, *(e[0] for e in data["pcm"]), *(e[0] for e in data["psg"])])
    end = max(last + 8, round(duration(tags) * FPS))
    return None, min(end, len(data["positions"]))


def convert(task):
    lib, code, song, tags, stem, ja = task
    rom = library(lib, code)
    data = capture(rom, code, song, tags)
    gc.collect()
    vgz, report = gba.encode(rom, data, tags, bounds=limits(data, tags))
    if report["warnings"] or report["clipped_rates"] or report["ymz_chips"] != 1:
        raise ValueError(f"Invalid {code} chip capture for {stem}")
    return stem, code, song, tags["artist"], ja, gzip.decompress(vgz), report


def notes(songs):
    lines = [
        "*" * 47,
        "* VGM music package                           *",
        "* http://vgmrips.net/                         *",
        "*" * 47,
        "Game name:           Final Fantasy Tactics",
        "                     Advance",
        "System:              Nintendo Game Boy Advance",
        "Sound hardware:      YMZ280B, Game Boy DMG",
        "",
        "Music credits:       Hitoshi Sakimoto,",
        "                     Nobuo Uematsu,",
        "                     Ayako Saso, Kaori Ohkoshi",
        "Game developer:      Square",
        "Game publisher:      Square",
        "Game release date:   2003-02-14 (Japan)",
        "",
        "Package created by:  denjhang",
        "Package version:     1.00",
        "",
        "Music in GSF playlist order",
        *package_txt.song_list(songs),
        "", "", "Notes:", "",
    ]
    paragraphs = [
        "GSF set by CaitSith2. Kilu tagged the US tracks 01 through 42 and 90 through 92. "
        "Dais tagged tracks 93 and 94 from the Japanese library. "
        "The title screen comes from a Chinese translation of the AFXJ version.",
        "The original numbering, English titles and composer credits follow the supplied "
        "playlist and tags. Japanese descriptions are editorial translations. "
        "The set labels 92 through 94 as Unknown Song 1, 2 and 3.",
        "The original MP2K driver sequences eight independent PCM voices and the PSG. "
        "YMZ280B plays the signed PCM8 instruments with their sample loops and the stereo "
        "levels before the mono mix. Game Boy DMG handles the PSG writes. The mixer "
        "reverb and final GBA output quantization are omitted.",
        "Loop points follow repeating track positions. Short cues retain the final releases "
        "and omit extended silent rests.",
    ]
    for para in paragraphs:
        lines.extend(textwrap.wrap(para, 47) + [""])
    return "\r\n".join(lines).encode("ascii")


def package(results, cover, tag):
    files, songs = {}, []
    for stem, code, song, artist, ja, raw, report in results:
        chips = "YMZ280B" + (" + Game Boy DMG" if any(report["psg_triggers"]) else "")
        fields = [stem[3:], ja, GAME, "ファイナルファンタジータクティクスアドバンス",
                  "Nintendo Game Boy Advance", "ゲームボーイアドバンス", artist,
                  AUTHORS[artist], "2003-02-14", "denjhang",
                  f"{code} ID {song}. MP2K on {chips}. Editorial Japanese title."]
        gd3 = 20 + struct.unpack_from("<I", raw, 20)[0]
        vgm = tag(raw[:gd3], fields)
        files[stem + ".vgm"] = vgm
        songs.append((stem + ".vgz", vgm))
    files[GAME + ".m3u"] = "".join(n + "\r\n" for n in files).encode("ascii")
    files[GAME + ".txt"] = notes(songs)
    files[GAME + ".png"] = cover
    return {GAME: files}


def build(source, covers, tag, jobs):
    if not 1 <= jobs <= 32:
        raise ValueError("--jobs must be between 1 and 32")
    if source.is_dir() and not (source / "!playlist.m3u").exists():
        paths = list(source.glob("Final Fantasy Tactics Advance*.7z"))
        if len(paths) != 1:
            raise ValueError("Expected one Final Fantasy Tactics Advance set")
        source = paths[0]
    cover = (covers / "AFXJ.png").read_bytes()
    with tempfile.TemporaryDirectory() as tmp:
        folder = source
        if source.is_file():
            folder = Path(tmp)
            try:
                subprocess.run(["tar", "-xf", str(source.resolve()), "-C", tmp,
                                "*.gsflib", "!playlist.m3u", "*.minigsf"], check=True)
            except (OSError, subprocess.CalledProcessError) as exc:
                raise ValueError(f"Cannot unpack {source.name} with tar") from exc
        tasks = list(tracks(folder))
        if jobs == 1:
            return package(map(convert, tasks), cover, tag)
        with ProcessPoolExecutor(jobs) as pool:
            return package(pool.map(convert, tasks), cover, tag)
