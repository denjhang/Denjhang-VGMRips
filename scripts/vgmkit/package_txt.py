"""English VGMRips package notes and duration tables."""

import struct
import textwrap


PORTS = {
    "kots": ("v1.1.0", "2026-12-26", "flame-zapper-kotsujin"),
    "touhou4": ("v1.2.1", "2026-12-25", "touhou-4"),
    "touhou5": ("v1.3.1", "2026-12-24", "touhou-5-mystic-square-md"),
}


def duration(samples):
    minutes, seconds = divmod((samples + 22050) // 44100, 60)
    if minutes < 60:
        return f"{minutes}:{seconds:02}"
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02}:{seconds:02}"


def song_list(songs):
    lines = ["Song name                           Length:",
             "                                    Total  Loop"]
    total = loops = 0
    for filename, data in songs:
        length, _, loop = struct.unpack_from("<III", data, 0x18)
        total += length
        loops += loop
        number, title = filename[:-4].split(" ", 1)
        # Keep a trailing usage label such as "(Stage 1)" together.
        name, sep, role = title.rpartition(" (")
        if sep and title.endswith(")"):
            title = name + sep + role.replace(" ", "\xa0")
        wrapped = textwrap.wrap(title, width=35, initial_indent=number + " ",
                                subsequent_indent=" " * (len(number) + 1),
                                break_on_hyphens=False)
        wrapped = [line.replace("\xa0", " ") for line in wrapped]
        lines.extend(wrapped[:-1])
        row = f"{wrapped[-1]:35}{duration(length):>5}"
        lines.append(row + (f"{duration(loop):>7}" if loop else "   -"))
    # The second summary column includes one more pass through each loop.
    full = duration(total + loops)
    stop = 39 if len(full) == 7 else 40
    lines.extend(["", "Total Length" + duration(total).rjust(stop - 12)
                  + full.rjust(47 - stop)])
    return lines


def mana_notes(songs, effects):
    """Format the two AVSE packs using the original playlist numbers."""
    lines = [
        "*" * 47,
        "* VGM " + ("sound effects package" if effects else "music package").ljust(40) + "*",
        "* http://vgmrips.net/                         *",
        "*" * 47,
        "Game name:           Sword of Mana",
        "Japanese title:      Shinyaku Seiken Densetsu",
        "System:              Nintendo Game Boy Advance",
        "Sound hardware:      YMZ280B" + ("" if effects else ", Game Boy DMG"),
        "",
        "Sound effects:       Tsukasa Masuko" if effects else "Music author:        Kenji Ito",
        "Sound program:       Tsukasa Masuko",
        "Game developer:      Brownie Brown",
        "Game publisher:      Square Enix",
        "Game release date:   2003-08-29 (Japan)",
        "",
        "Package created by:  denjhang",
        "Package version:     1.00",
        "",
        "Sounds in driver ID order" if effects else "Music in GSF playlist order",
        *song_list(songs),
        "", "", "Notes:", "",
    ]
    notes = [
        "Source: US GSF set by CaitSith2, tagged by Kilu. The image shows the US title screen.",
        "The original driver sequences individual instruments. YMZ280B plays the signed "
        "samples at their original four playback rates. Each instrument keeps its loop points.",
    ]
    if effects:
        notes += [
            "These three sounds use a separate bank in the GSF library. The original playlist "
            "does not list them. Their titles describe the patterns heard in the driver.",
            "IDs 43 and 45 layer parts of different lengths. Each excerpt includes two passes "
            "of the longest part. ID 44 loops a stereo pair without restarting either voice.",
        ]
    else:
        notes += [
            "Track numbers and English titles follow the original playlist. The Japanese titles "
            "of bonus tracks 91 to 93 are editorial.",
            "The prologue has five parts with different loop points. A full combined cycle "
            "takes 12480 video frames. In tracks 06 and 16 one pulse part drifts by one frame "
            "per cycle. The PCM parts set the VGM loop length.",
            "Game Boy DMG plays the four PSG channels. The original output quantization "
            "and analog filtering are omitted. Use a player that supports both chips.",
        ]
    for para in notes:
        lines.extend(textwrap.wrap(para, 47) + [""])
    return "\r\n".join(lines).encode("ascii")


def gba_effects(code, game, date, kind, songs):
    """Use hundredths for effects too short to show up in whole seconds."""
    voice = kind == "Voices"
    chips = "YMZ280B" if voice else "YMZ280B, Game Boy DMG"
    lines = [
        "*" * 47,
        "* VGM " + (kind.lower() + " package").ljust(40) + "*",
        "* http://vgmrips.net/                         *",
        "*" * 47,
        "Game name:           " + game.replace(" - ", " -\r\n" + " " * 21),
        "Package:             " + kind,
        "System:              Nintendo Game Boy Advance",
        "Sound hardware:      " + chips,
        "Game developer:      Flight-Plan",
        "Game publisher:      Banpresto",
        "Game release date:   " + date,
        "",
        "Package created by:  denjhang",
        "Package version:     1.00",
        "",
        "Sound Mode order" if voice else "MP2K sound ID order",
        "Track name                         Seconds Loop",
    ]
    total = 0
    for name, data in songs:
        length, _, loop = struct.unpack_from("<III", data, 0x18)
        total += length
        wrapped = textwrap.wrap(name, 34, subsequent_indent="    ", break_on_hyphens=False)
        lines.extend(wrapped[:-1])
        lines.append(f"{wrapped[-1]:34}{length/44100:8.2f}" + ("  Yes" if loop else "    -"))
    lines.extend(["", "Total length (one pass) " + duration(total), "", "Notes:", ""])
    notes = ["Extracted from a Chinese fan translation of the Japanese GBA release. "
             "The PNG is the Japanese title screen."]
    if voice:
        notes.append("The number in parentheses is the original sound ID. Character names "
                     "follow the voice menu. Each track plays the entire sample once at 15768 Hz.")
        if code == "B3CJ":
            notes.append("Tracks 001-685 cover Sound Mode, including 108 external ADPCM "
                         "clips decoded to PCM16. ID 1254 is an extra voice outside the menu.")
    else:
        notes.append("The sound IDs are from the game. Descriptive names refer to the sound "
                     "or instrument type. Known fanfares retain their music pack titles.")
        if code == "AB4J":
            notes.append("ID 117 has two phrases separated by nearly 25 seconds of silence. "
                         "They are separate tracks here. ID 181 is an excerpt of two noise cycles "
                         "with a pulse part of a different length.")
        if code == "B3CJ":
            notes.append("IDs 1792, 1793, 1797 and 1798 trigger pulse tones in the voice ID range.")
    for paragraph in notes:
        lines.extend(textwrap.wrap(paragraph, 47) + [""])
    return "\r\n".join(lines).encode("ascii")


def gba_notes(code, game, date, songs):
    """Use the same column widths, length convention and CRLF as the MD sets."""
    story = code == "B3CJ"
    authors, page = {
        "AB4J": (["Kiyohiro Sada", "Minako Adachi", "Kohei Matsuoka"], 1355),
        "BSKJ": (["Kohei Matsuoka"], 1478),
        "B3CJ": (["Minako Adachi", "Seiichi Kakehashi", "Kohei Matsuoka",
                  "Kiyohiro Sada"], 1520),
    }[code]
    lines = [
        "*" * 47,
        "* VGM music package                           *",
        "* http://vgmrips.net/                         *",
        "*" * 47,
        "Game name:           " + game.replace(" - ", " -\r\n" + " " * 21),
        "System:              Nintendo Game Boy Advance",
        "Music hardware:      YMZ280B, Game Boy DMG",
        "",
        "Music author:        " + (",\r\n" + " " * 21).join(authors),
        "Game developer:      Flight-Plan",
        "Game publisher:      Banpresto",
        "Game release date:   " + date,
        "",
        "Package created by:  denjhang",
        "Package version:     " + ("1.01" if story else "1.00"),
        "",
        "First appearances and extras" if story else "Song list, in GSF playlist order:",
        *song_list(songs),
        "", "", "Notes:", "",
    ]
    details = {
        "AB4J": [
            "The first game uses two PCM voices alongside the Game Boy PSG. "
            "This pack follows Dais's sequence of in-game appearances. The four "
            "fanfares numbered 91-94 in the GSF set are tracks 33-36 here.",
            "The Japanese titles follow the third game's Sound Mode. Game Over "
            "and the four fanfares use descriptive labels from the GSF set.",
        ],
        "BSKJ": [
            "Kohei Matsuoka wrote the music for the second game. Tracks 01-34 "
            "also appear in the third game's Sound Mode. The GSF set identifies "
            "track 35 as the cue for completing a weapon.",
            "English track names are based on the tags by SilvrDragn23112.",
        ],
        "B3CJ": [
            "001-020  Title and Day 1 through the opening\n"
            "021-025  Day 2\n026-027  Day 3\n028-029  Day 4\n"
            "030-033  Days 5, 7, 8 and 10\n034-039  Final day and epilogue\n"
            "040-042  Battle Mode, defeat, side activities\n"
            "043-073  Swordcraft Story (Sound Mode)\n"
            "074-107  Swordcraft Story 2 (Sound Mode)\n"
            "108-111  Short jingles",
            "Tracks 001-039 follow a new game with wins, no shop detours and "
            "the hammer returned on Day 2. A playthrough of Day 1 and the "
            "B3CJ event scripts establish this order. Repeats are omitted.",
            "The first mine chase keeps Hurry Up!! over the map. Along the "
            "Rocky Trail starts on the next visit. The Louise Ruins first "
            "plays during the search for medicine, well before the ruins.",
            "Entering the village shop early can move 021 into Day 1. "
            "Declining to return the hammer moves 026 between 021 and 022. "
            "Tracks 040-042 have no fixed story position.",
            "Original driver IDs for tracks 001-042\n"
            "01 31 09 06 11 32 36 29 13 38\n"
            "27 34 35 39 04 41 40 37 05 02\n"
            "28 18 20 16 26 33 19 14 17 15\n"
            "21 22 23 24 25 42 07 08 03 10 12 30",
            "The third game includes music from the first two adventures in "
            "its Sound Mode. The original driver's song IDs and voice events "
            "identify the returning tracks. Kiyohiro Sada's credit applies "
            "to returning music from Swordcraft Story.",
            "The English titles of the new pieces are translations. The four "
            "jingles use editorial titles. IDs 115 and 123 have conditional "
            "calls in the workshop, and 267 in the lottery. The first uses "
            "are uncertain. ID 291 remains unidentified. All tracks retain "
            "their original GD3 notes and driver IDs.",
            "Music credits for the new pieces follow the composition credits "
            "listed by MobyGames. Returning music retains the earlier games' "
            "credits. Group credits apply where individual credits are unknown.",
        ],
    }
    paragraphs = details[code] + [
        "VGMKit ran the MP2K driver in the Japanese GSF set ripped by CaitSith2. "
        "Each PCM instrument plays from the YMZ280B sample ROM. Game Boy DMG "
        "registers control the pulse, wave and noise channels.",
        "The chip clock varies by track to reduce pitch rounding. The player "
        "must support the clocks in the VGM headers. The mix omits the "
        "driver's software reverb.",
    ]
    if code != "AB4J":
        paragraphs.append("PCM voices keep their stereo levels before the GBA "
                          "driver combines them into a mono signal.")
    paragraphs.append("Title screen from Libretro Thumbnails. Japanese track names "
                      "follow the Sound Mode lists documented below.")
    for paragraph in paragraphs:
        for line in paragraph.splitlines():
            lines.extend(textwrap.wrap(line, 47, replace_whitespace=False,
                                       break_on_hyphens=False))
        lines.append("")
    for ref in ([1520, 1355, 1478] if code == "B3CJ" else [page]):
        lines.append(f"https://w.atwiki.jp/gamemusicbest100/pages/{ref}.html")
    if code == "B3CJ":
        lines.append("https://w.atwiki.jp/wiki7_nakanohito/pages/4.html")
        lines.append("https://www.mobygames.com/game/28500/summon-night-craft-sword-"
                     "monogatari-hajimari-no-ishi/credits/gameboy-advance/")
    lines.extend(["", "", "Package history:", "1.00 2026-12-30 denjhang: Initial release."])
    if story:
        lines.append("1.01 2026-12-30 denjhang: Story order.")
    lines.append("")
    return "\r\n".join(lines).encode("ascii")


def notes(kind, version):
    if kind == "kots":
        yield ("MADevil ported the PC-98 game by CO2-PRO and Team Kotsujin "
               f"to the Mega Drive. This pack uses {version}. The music comes "
               "from the six-channel FM version for the PC-9801-86.")
        yield ("Nobuhisa Shinoda also used the name I.C.KaZe. "
               "Yum converted the sound for the PC-98 game. The original "
               "credits list both composers together without assigning "
               "individual tracks.")
        yield ('The seventh Sound Test entry is marked "-" and plays silence. '
               'The other 14 entries are included. "Silent Corony" follows '
               'the menu spelling. "Top of Attacker" plays in Score Mode.')
    else:
        yield (f"This pack uses {version} of MADevil's Mega Drive port of "
               "the PC-98 game by ZUN Soft. The port converts the original "
               "PMD music and plays samples through the YM2612 DAC.")
        yield ("ZUN is the pen name of Junya Ota. MADevil made the Mega Drive port.")
        yield ("The ZUN Soft logo music plays at startup. The remaining "
               "titles follow the Music Room, with abbreviations expanded.")
        if kind == "touhou5":
            yield ("Tracks 002-024 are from Mystic Square. The Music Room "
                   "also includes tracks from four earlier games.")
            yield ("025-038  Highly Responsive to Prayers\n"
                   "039-056  Story of Eastern Wonderland\n"
                   "057-080  Phantasmagoria of Dim. Dream\n"
                   "081-108  Lotus Land Story")
            yield ('"Unused" refers to the original PC-98 games. These '
                   'pieces can be played in the Music Room.')
    yield ("VGMKit ran the cartridge's Z80 sound driver and logged the "
           "chip writes. This version of XGM2 uses YM2612 timer B to "
           "set the tempo. The loop points follow the driver's song "
           "counter. Short holds at the end of one-shot cues do not repeat.")


def render(kind, game, songs):
    version, date, slug = PORTS[kind]
    authors = (["Nobuhisa Shinoda", "Allex"] if kind == "kots" else ["ZUN"])
    authors.append("MADevil")
    lines = [
        "*" * 47,
        "* VGM music package                           *",
        "* http://vgmrips.net/                         *",
        "*" * 47,
        "Game name:           " + game.replace(" - ", " -\r\n" + " " * 21),
        "System:              Sega Mega Drive / Genesis",
        "Music hardware:      YM2612, SN76489",
        "",
        "Music author:        " + (",\r\n" + " " * 21).join(authors),
        "Game developer:      MADevil",
        "Game publisher:      MADevil",
        "Game release date:   " + date,
        "",
        "Package created by:  denjhang",
        "Package version:     1.00",
        "",
        "Song list, in approximate game order:",
        *song_list(songs),
        "", "", "Notes:",
    ]
    for paragraph in notes(kind, version):
        for line in paragraph.splitlines():
            lines.extend(textwrap.wrap(line, 47, replace_whitespace=False,
                                       break_on_hyphens=False))
        lines.append("")
    lines.append("https://madevil666.itch.io/" + slug)
    if kind == "kots":
        lines.extend(["https://www.mobygames.com/game/54104/flame-zapper-kotsujin/credits/pc98/",
                      "https://github.com/MADevil666/kotsujin-md/blob/main/megadrive/src/son.c"])
    else:
        lines.append("https://w.atwiki.jp/toho_karaoke/pages/137.html")
    lines.extend(["", "", "Package history:",
                  "1.00 2026-12-28 denjhang: Initial release.", ""])
    return "\r\n".join(lines).encode("ascii")
