"""Convert four tagged Game Boy Advance Pokémon sets from local miniGSFs."""

import gc
import struct

from gba_gsf_sets import Album, Bank, build_set, encode, library
from gba_sappy import Driver, FPS, Player, duration, trace
from gba_sting import bounds


AUTHORS = "Junichi Masuda, Go Ichinose, Morikazu Aoki"
PINBALL = "Kazuya Suyama, Ayumi Sano"
NAMES = {"Junichi Masuda": "増田順一", "Go Ichinose": "一之瀬剛", "Morikazu Aoki": "青木森一",
         "Kazuya Suyama": "巣山員也", "Ayumi Sano": "佐野あゆみ"}
TITLES = "pokemon_titles.json"
GAMES = {
    "AXPE": Album(
        "AXPE", "Pokemon Sapphire", "ポケットモンスター サファイア", "2002-11-21",
        "Game Freak", AUTHORS,
        "1b082636afdaaafed6ddac157d3764a683e36a07620384c155b4694fac64da8d",
        (Bank("AXPE", Driver("AXPE", 0x08FFFFFC, 2, False,
                             (0x081DDDC9, 0x081DDE89, 0x081DDE7D, 0x081DD769)),
              "AGB-AXPE-USA.gsflib",
              "5ea5f001f774a68cdfad1f7ba37d77256c1f29366da85c94f2ea9e1f06bf89df",
              "6350d152aca9833bd9e6b4a008aafee1a3f775e84de6012e6d63a94eb8a8c43f"),),
        TITLES, ("US set ripped by CaitSith2 and tagged by Agu Fungus. Both discs and "
                 "all seven bonus tracks are included. The PSG parts use Game Boy DMG.",)),
    "BPEE": Album(
        "BPEE", "Pokemon Emerald", "ポケットモンスター エメラルド", "2004-09-16",
        "Game Freak", AUTHORS,
        "c8f9f701f1a6aedf78db0bcfb368b8914ff1028d51253da5916324fac05108e0",
        (Bank("BPEE", Driver("BPEE", 0x08E3D160, 2, False), "AGB-BPEE-USA.gsflib",
              "4129f5208b1079a67c86a56faa55bde5fb8e86a594d37b43d6114ac2c5b05233",
              "d119d530c60a0e5780b835cc6e9be72c6c0c8cf5867c4304eeb9bf2a52d90e4e"),),
        TITLES, ("US set ripped by CaitSith2 and tagged by Agu Fungus. This playlist "
                 "contains the sixteen additions in Emerald. Shared music is available "
                 "in the Sapphire pack. The PSG parts use Game Boy DMG.",)),
    "BPGJ": Album(
        "BPGJ", "Pokemon LeafGreen", "ポケットモンスター リーフグリーン", "2004-01-29",
        "Game Freak", AUTHORS,
        "40ef172e3372f80c1a5654eabd6749853247046f08e5468437a26f6106d4e1a1",
        (Bank("BPGJ", Driver("BPGJ", 0x08FFFFFC, 2, False,
                             (0x081DD081, 0x081DD141, 0x081DD135, 0x081DCA21)),
              "AGB-BPGJ-JPN.gsflib",
              "73846663358568342d7a9b55fcba087cdd8b0606e13ce56de917a68461a2e6af",
              "a0248bacbbcf2915580a5149544d26931f16a9603fb7a52567b36ae0732e6d11"),),
        TITLES, ("Japanese set ripped by CaitSith2 and tagged by ph_kom741. The three "
                 "parts of track 04 and the four bonus cues keep their original numbers. "
                 "The PSG parts use Game Boy DMG.",)),
    "BPPJ": Album(
        "BPPJ", "Pokemon Pinball: Ruby & Sapphire", "ポケモンピンボール ルビー＆サファイア",
        "2003-08-01", "Jupiter", PINBALL,
        "59924c997a7b4f6945d21c1536a99a9bad71a72a23389758a5967fc10decea08",
        (Bank("BPPJ", Driver("BPPJ", 0x08093A38, 2, False), "AGB-BPPJ-JPN.gsflib",
              "a322b0df34e6180ee5bf449fee56ff7366cf48b5d82a771aa99db66f67c84d6d",
              "f8355baae1d513d951aae7ca48e9350c2029f46911d36e98ba69173558ca7e2f"),),
        TITLES, ("Japanese set ripped by CaitSith2 and tagged by Datschge. The GSF set "
                 "has no composer tags. The game credits Kazuya Suyama and Ayumi Sano "
                 "for sound composition. Some pieces adapt music from Ruby and Sapphire. "
                 "Tracks 33 to 38 keep the unidentified titles in the source.",)),
}


class PokemonPlayer(Player):
    def __init__(self, driver, rom, song):
        super().__init__(driver, rom, song)
        # AXPE and BPPJ give SoundMain a 60-scanline deadline. Unicorn
        # holds VCOUNT at line 159 after init, which otherwise makes the
        # mixer skip every PCM envelope. Disable that deadline as the
        # other two sets do. Voice allocation still runs on the GBA side.
        self.cpu.mem_write(self.info + 12, b"\0")
        # These four checked libraries share the same SoundMainRAM.
        # Skip the output buffer fill and only the repeating-wave mix
        # after envelope updates. One-shots keep their native lifetimes.
        for src, dst in ((0, 0x8E), (0x182, 0x398)):
            opcode = 0xE000 + (dst - src - 4) // 2
            self.cpu.mem_write(self.mixer + src, struct.pack("<H", opcode))


def credits(task):
    code = task.bank.key
    artist = PINBALL if code == "BPPJ" else task.tags["artist"]
    japanese = "、".join(NAMES[name] for name in artist.split(", "))
    note = f"{code} ID {task.song}. MP2K instruments. GBA mixer reverb omitted."
    if code == "BPPJ":
        note += " Game-wide sound composition credit."
    return artist, japanese, note


def measure(data, code, song, tags):
    if (code, song) in (("AXPE", 425), ("BPGJ", 338), ("BPPJ", 8), ("BPPJ", 12)):
        # Rope Way, PokeFlute, Pinball Opening and Game Over leave the
        # player waiting silently. Require every key-off before the tag.
        end = round(duration(tags) * FPS)
        if any(event[0] >= end for event in data["pcm"] + data["psg"]):
            raise ValueError(f"Unexpected events past the end of {code} {song}")
        return None, end
    return bounds(data, not data["positions"][-1])


def convert(task):
    gc.collect()
    rom = library(task.library, task.bank)
    seconds = duration(task.tags) + 7
    # Battle Tower changes tempo. Evolution and Mt. Moon need more
    # than the GSF tag to confirm two complete passes after the intro.
    if (task.bank.key, task.song) in (("BPEE", 465), ("BPGJ", 264),
                                    ("BPGJ", 331), ("BPPJ", 26)):
        seconds = duration(task.tags) * 1.6 + 30
    data = trace(task.bank.driver, rom, task.song, seconds, stop_on_idle=True,
                 player_type=PokemonPlayer)
    return encode(task, data, measure(data, task.bank.key, task.song, task.tags))


def build(source, covers, tag, jobs):
    return build_set(source, covers, tag, jobs, GAMES.values(), convert, credits)
