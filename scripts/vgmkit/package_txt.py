"""English VGMRips package text for the three timer-driven MD ports."""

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
