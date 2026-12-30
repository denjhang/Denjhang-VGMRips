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
    authors, page = {
        "AB4J": (["Kiyohiro Sada", "Minako Adachi", "Kohei Matsuoka"], 1355),
        "BSKJ": (["Kohei Matsuoka"], 1478),
        "B3CJ": (["Minako Adachi", "Seiichi Kakehashi", "Kohei Matsuoka",
                  "Kiyohiro Sada (reprises)"], 1520),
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
        "Package version:     1.00",
        "",
        "Song list, in GSF playlist order:",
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
            "The third game includes music from the first two adventures in "
            "its Sound Mode. The original driver's song IDs and voice events "
            "identify the returning tracks.",
            "001-042  Hajimari no Ishi\n043-073  Swordcraft Story\n"
            "074-107  Swordcraft Story 2\n108-111  Short jingles",
            "The English titles of the new pieces are translations. The four "
            "jingles have descriptive titles chosen for this pack. Their uses "
            "in the game have not been confirmed.",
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
        lines.append("https://www.mobygames.com/game/28500/summon-night-craft-sword-"
                     "monogatari-hajimari-no-ishi/credits/gameboy-advance/")
    lines.extend(["", "", "Package history:",
                  "1.00 2026-12-30 denjhang: Initial release.", ""])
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
    authors = (["Nobuhisa Shinoda", "Allex"] if kind == "kots" else ["ZUN (Junya Ota)"])
    authors.append("MADevil (MD port)")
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
