"""Verify both copies of the curated GBA sets and assemble their main playlists."""

import gzip
import zipfile


FIRST = (
    "Golden Sun", "Golden Sun - The Lost Age",
    "Riviera - The Promised Land", "Yggdra Union - We'll Never Fight Alone",
    "Magical Vacation", "Castlevania - Aria of Sorrow", "Iridion II",
    "Mega Man Zero", "Mega Man Zero 2", "Mega Man Zero 3", "Mega Man Zero 4",
    "Castlevania - Circle of the Moon", "Mother 3",
    "Pokemon Mystery Dungeon - Red Rescue Team", "Final Fantasy Tactics Advance",
)
SECOND = (
    "Final Fantasy I & II - Dawn of Souls", "Final Fantasy IV Advance",
    "Final Fantasy V Advance", "Final Fantasy VI Advance", "Mother 1+2",
    "Castlevania - Harmony of Dissonance", "Iridion 3D", "Mega Man & Bass",
    "Mega Man Battle Network", "Mega Man Battle Network 3 White",
    "Mega Man Battle Network 4 - Red Sun", "Mega Man Battle Network 5 - Team Proto Man",
    "Mega Man Battle Network 6 - Cybeast Gregar", "Mega Man Battle Chip Challenge",
    "Final Fight One", "Pokemon Sapphire", "Pokemon LeafGreen", "Pokemon Emerald",
    "Pokemon Pinball - Ruby & Sapphire",
)
EXTRAS = ("Magical Vacation (Sound Effects)", "Iridion II (Title Variations)",
          "Mother 3 (Additional Tracks)")


def compare(folder, archive, entry, verify):
    game = folder.name
    with zipfile.ZipFile(archive) as z:
        if verify(z) != (entry["folder"], entry["count"]):
            raise ValueError(f"Incorrect archive for {game}")
        playlist = game + ".m3u"
        tracks = z.read(playlist).decode("ascii").splitlines()
        names = [t[:-4] + ".vgm" for t in tracks]
        if (folder / playlist).read_text("ascii").splitlines() != names:
            raise ValueError(f"Wrong track order in {playlist}")
        extras = [game + ".txt", game + ".png"]
        if {p.name for p in folder.iterdir()} != set(names + extras + [playlist]):
            raise ValueError(f"Unexpected directory contents for {game}")
        for name in extras:
            if (folder / name).read_bytes() != z.read(name):
                raise ValueError(f"Attachment mismatch in {name}")
        for name, packed in zip(names, tracks, strict=True):
            if (folder / name).read_bytes() != gzip.decompress(z.read(packed)):
                raise ValueError(f"VGM mismatch in {game}/{name}")
        return [f"{game}/{name}\r\n" for name in names]


def assemble(root, catalog, verify):
    music = root / "Game Boy Advance"
    archives = root / "ZIP" / "Game Boy Advance"
    first, second = [], []
    for game in FIRST + SECOND + EXTRAS:
        entry = catalog[game]
        archive = archives / (entry["folder"].replace(" ", "_") + ".zip")
        tracks = compare(music / game, archive, entry, verify)
        if game in FIRST:
            first.extend(tracks)
        elif game in SECOND:
            second.extend(tracks)
        print(game, len(tracks))
    path = music / "GBA Selection.m3u"
    old = "".join(first).encode("ascii")
    new = old + "".join(second).encode("ascii")
    if path.exists() and path.read_bytes() not in (old, new):
        raise ValueError(f"Existing playlist has local changes: {path}")
    if not path.exists() or path.read_bytes() != new:
        path.write_bytes(new)
    print(path, len(first) + len(second))
