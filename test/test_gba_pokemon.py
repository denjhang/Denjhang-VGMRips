import json
from pathlib import Path
import struct
import sys
import unittest
from unittest.mock import Mock, patch


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts" / "vgmkit"
sys.path.insert(0, str(SCRIPTS))
import gba_gsf_sets as sets
import gba_pokemon as pokemon


class PokemonTest(unittest.TestCase):
    def test_original_playlists(self):
        titles = json.loads((SCRIPTS / "pokemon_titles.json").read_text("utf8"))
        counts = {"AXPE": 118, "BPEE": 16, "BPGJ": 86, "BPPJ": 38}
        self.assertEqual(set(titles), set(pokemon.GAMES))
        for code, total in counts.items():
            self.assertEqual(len(titles[code]), total)
            self.assertEqual(len({n for n, title in titles[code] if title}), total)
        self.assertEqual([n for n, _ in titles["BPGJ"][3:6]], [323, 324, 325])
        self.assertEqual(titles["BPPJ"][-1][0], 331)

    def test_early_and_late_gsf_stubs(self):
        drivers = {code: game.banks[0].driver for code, game in pokemon.GAMES.items()}
        self.assertEqual(drivers["AXPE"].routines[0], 0x081DDDC9)
        self.assertEqual(drivers["BPGJ"].routines[0], 0x081DD081)
        self.assertIsNone(drivers["BPEE"].routines)
        self.assertIsNone(drivers["BPPJ"].routines)

    def test_voice_deadline(self):
        player = pokemon.PokemonPlayer.__new__(pokemon.PokemonPlayer)
        player.cpu = Mock()
        player.info, player.mixer = 0x02000000, 0x03001000
        with patch.object(pokemon.Player, "__init__", return_value=None):
            player.__init__(None, None, 1)
        player.cpu.mem_write.assert_any_call(player.info + 12, b"\x00")
        self.assertEqual(player.cpu.mem_write.call_count, 3)

    def test_silent_pcm_is_an_error(self):
        data = dict(pcm=[(0, 0, 0x08000100, 100, 0, 0)])
        with patch.object(sets, "library", return_value=b""):
            with self.assertRaisesRegex(ValueError, "envelopes"):
                sets.encode(Mock(stem="track"), data, (None, 1))

    def test_quiet_tail_keeps_last_note(self):
        tags = {"length": "0:12.243"}
        data = dict(pcm=[(730, 2, 0, 0, 0, 0)], psg=[])
        self.assertEqual(pokemon.measure(data, "AXPE", 425, tags), (None, 731))
        data["psg"].append((731, 0, 1, 0))
        with self.assertRaises(ValueError):
            pokemon.measure(data, "AXPE", 425, tags)

    def test_game_wide_credits(self):
        bank = pokemon.GAMES["BPPJ"].banks[0]
        track = sets.Track(None, bank, "01 Title", 1, {}, "タイトル")
        artist, japanese, note = pokemon.credits(track)
        self.assertEqual(artist, "Kazuya Suyama, Ayumi Sano")
        self.assertEqual(japanese, "巣山員也、佐野あゆみ")
        self.assertIn("BPPJ ID 1", note)

    def test_slide_across_octaves(self):
        rom = struct.pack("<HHIII", 0, 0x4000, 8192 << 10, 1, 8) + bytes(range(8))
        data = dict(rate=8192, pcm=[(0, 0, sets.ROM, 4096 << 10, 100, 100),
                                   (1, 0, -1, 33528 << 10, 64, 64)])
        self.assertEqual(sets.tune(rom, data, 2)[0], rom)
        expanded, adjusted = sets.tune(rom, data, 2, max_rate=68_000)
        self.assertEqual(struct.unpack_from("<II", expanded, 8), (2, 16))
        self.assertEqual([v[3] for v in adjusted["pcm"]], [4096 << 11, 33528 << 11])
        with self.assertRaises(ValueError):
            sets.tune(rom, data, 2, max_rate=0)


if __name__ == "__main__":
    unittest.main()
