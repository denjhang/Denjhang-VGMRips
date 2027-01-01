"""VGM release tools: extract supported builds and verify complete packaged sets."""

import argparse
import gzip
import hashlib
import io
import json
import struct
import sys
import zipfile
from importlib import import_module
from pathlib import Path

catalog = json.loads(Path(__file__).with_name("catalog.json").read_text("utf8"))
n64_path = Path(__file__).with_name("n64_catalog.json")
n64_catalog = json.loads(n64_path.read_text("utf8")) if n64_path.exists() else {}
md_path = Path(__file__).with_name("md_catalog.json")
md_catalog = json.loads(md_path.read_text("utf8")) if md_path.exists() else {}
nes_path = Path(__file__).with_name("nes_catalog.json")
nes_catalog = json.loads(nes_path.read_text("utf8")) if nes_path.exists() else {}
historical = json.loads(Path(__file__).with_name("historical.json").read_text("utf8"))
gba_sounds = json.loads(Path(__file__).with_name("gba_se_packs.json").read_text("utf8"))
revisions = {
    "kots": "400ddbca6a32320a40fb07a1aa504e26de1b07d1e9cafdbb77bdc3e68468a44c",
    "touhou4": "6696a53f49d51bd7ad1e8ada95e249804b925da69564377542b0aa8c2daed740",
    "touhou5": "b08a978aa6986c60b8d07844ab6f87d136aa6ef29b62576952b80e9bb0de9301",
    "lag": "b95c9fbaa2932c40e120ee35020897fd02528187a4a3bfe966e9e333e1776c0b",
    "lilly": "8a0bcad0f800f2fd309b4b68230abcd187f4842623b62238bb759d2253656e92",
    "cho": "61e12dd940b25a90c4fd06533358b8de5408696fda6de3eac467f4dc32a035f9",
    "ct": "94f52e9cfc55af7394a042827abc5e9a13c0567bef186ca1db71464d54d33a12",
    "ff": "ef41cbc56139aa2484d371872b68a30f30f009ce1c23cd03e0ff80f8478fa929",
    "ffs": "e7b53995690c55dbb1fbe95349a0dce5fe3ed6106d5610d1cd394f93dda43fea",
    "gga3": "9fdfba84bbd953e0126c4eb2fb7947c3bb70d536dc1722f38cb339993a4b16c0",
}


def sha(b):
    return hashlib.sha256(b).hexdigest()


def require(test, msg):
    if not test:
        raise ValueError(msg)


def read_input(key, path):
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as z:
            valid = [
                i
                for i in z.infolist()
                if (
                    i.filename.split("/")[-1] == "testrom.bin"
                    if key == "ct"
                    else i.filename.lower().endswith(
                        ".bin" if key in ("ff", "kots", "touhou4", "touhou5")
                        else {"ffs": ".gg", "gga3": ".sms"}.get(key, ".rom")
                    )
                )
            ]
            require(
                len(valid) == 1 and valid[0].file_size <= 32 * 1024**2,
                "Expected one matching image in ZIP",
            )
            b = z.read(valid[0])
    else:
        require(path.stat().st_size <= 32 * 1024**2, "Image too large")
        b = path.read_bytes()
    require(
        sha(b) == revisions[key],
        f"Unsupported {key} revision. Expected SHA-256 {revisions[key]}, got {sha(b)}",
    )
    return b


def tag(data, fields):
    require(len(fields) == 11 and not any("\0" in x for x in fields), "Invalid GD3")
    b = bytearray(data)
    struct.pack_into("<I", b, 20, len(b) - 20)
    payload = ("\0".join(fields) + "\0").encode("utf-16le")
    b += b"Gd3 " + struct.pack("<II", 0x100, len(payload)) + payload
    struct.pack_into("<I", b, 4, len(b) - 4)
    return bytes(b)


def decode(raw):
    # The expansion bound also applies to VGZ inside ZIP.
    if raw.startswith(b"\x1f\x8b"):
        with gzip.GzipFile(fileobj=io.BytesIO(raw)) as f:
            raw = f.read(32 * 1024**2 + 1)
    require(
        64 <= len(raw) <= 32 * 1024**2 and raw[:4] == b"Vgm ", "Bad VGM header or size"
    )

    def u(p):
        return struct.unpack_from("<I", raw, p)[0]

    end = 20 + u(20)
    require(
        u(4) == len(raw) - 4
        and 64 <= end <= len(raw) - 12
        and raw[end : end + 4] == b"Gd3 ",
        "Bad file or GD3 offset",
    )
    require(end + 12 + u(end + 8) == len(raw), "Bad GD3 length")
    h = raw[end + 12 :].decode("utf-16le").split("\0")
    require(len(h) == 12 and not h[-1], "Bad GD3 field count")
    return raw, h[:-1]


def write_track(b, track):
    result = tag(b, track["gd3"])
    require(sha(result) == track["sha256"], "Capture differs: " + track["filename"])
    return result


def gba_files(source, entry, cover):
    """Retag by MP2K song ID, preserving the complete chip log and loop header."""
    import package_txt

    code = entry["code"]
    tracks = entry["tracks"]
    rows = json.loads((source / "tracks.json").read_text("utf8"))
    by_id = {row["song"]: row["file"] for row in rows}
    require(len(by_id) == len(rows) == len(tracks) and set(by_id) == {t["id"] for t in tracks},
            f"{code}: expected the complete, unmodified capture set")
    files, songs = {}, []
    game, date = tracks[0]["gd3"][2], tracks[0]["gd3"][8]
    for tr in tracks:
        src = by_id[tr["id"]]
        require(Path(src).name == src and src.endswith(".vgz"), "Invalid capture filename")
        raw, _ = decode((source / src).read_bytes())
        gd3_offset = 20 + struct.unpack_from("<I", raw, 20)[0]
        data = write_track(raw[:gd3_offset], tr)
        number = tr["filename"].split(" ", 1)[0]
        songs.append((number + " " + tr["gd3"][0] + ".vgz", data))
        files[tr["filename"][:-4] + ".vgm"] = data
    files[game + ".png"] = cover.read_bytes()
    files[game + ".txt"] = package_txt.gba_notes(code, game, date, songs)
    playlist = "".join(name + "\r\n" for name in files if name.endswith(".vgm"))
    files[game + ".m3u"] = playlist.encode("ascii")
    return files


def release_zip(files, *, forum=False):
    """Accept an MD-style working directory or an already compressed pack."""
    if forum and "Cover.jpg" in files:
        # Verify the original edition before dropping its optional artwork.
        release_zip(files)
        files = {name: data for name, data in files.items() if name != "Cover.jpg"}
    buf = io.BytesIO()
    raw = any(name.endswith(".vgm") for name in files)
    gba_release = (any(key.startswith("gba-") and set(entry["extras"]) <= files.keys()
                       for key, entry in catalog.items())
                   or any(name + ".m3u" in files for name in gba_sounds))
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in sorted(files.items()):
            if name.endswith(".vgm"):
                name = name[:-4] + ".vgz"
                data = gzip.compress(data, 9, mtime=0)
            elif raw and name.endswith(".m3u"):
                data = data.replace(b".vgm\r\n", b".vgz\r\n").replace(b".vgm\n", b".vgz\n")
            if gba_release:
                # Store this edition's date instead of the time of each rebuild.
                name = zipfile.ZipInfo(name, (2026, 12, 30, 0, 0, 0))
            z.writestr(name, data, compress_type=zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(buf) as z:
        result = verify(z, forum=forum)
    return buf.getvalue(), result


def gba_se_pack(source, covers, root, jobs):
    import gba_se

    require(1 <= jobs <= 32, "--jobs must be between 1 and 32")
    image, rom = gba_se.read_image(source)
    code = image.driver.code
    entry = catalog["gba-" + code.lower()]
    cover = (covers / (code + ".png")).read_bytes()
    effects, voices = gba_se.banks(image, rom)
    outputs = []
    for speech in ([False, True] if voices else [False]):
        kind = "Voices" if speech else "Sound Effects"
        name = entry["tracks"][0]["gd3"][2] + " (" + kind + ")"
        stem = gba_sounds[name]["folder"].replace(" ", "_")
        archive = root / "ZIP" / "Game Boy Advance" / (stem + ".zip")
        require(not archive.exists(), "Output already exists for " + name)
        clips = (gba_se.dialogue(image, rom, voices) if speech else
                 gba_se.effects(image, rom, effects, jobs))
        files = gba_se.package(entry, clips, speech, cover, tag)
        packed, result = release_zip(files)
        require(result[0] == gba_sounds[name]["folder"], "Unexpected SE package identity")
        outputs.append((archive, packed, result[1]))
    for archive, packed, count in outputs:
        archive.parent.mkdir(parents=True, exist_ok=True)
        with archive.open("xb") as f:
            f.write(packed)
        print(archive, count, sha(packed))


def release_gba_sets(sets, root):
    """Check every member and destination before writing any of the sets."""
    prepared = []
    for game, files in sets.items():
        folder = root / "Game Boy Advance" / game
        stem = gba_sounds[game]["folder"].replace(" ", "_")
        archive = root / "ZIP" / "Game Boy Advance" / (stem + ".zip")
        require(not folder.exists() and not archive.exists(), f"Output already exists for {game}")
        packed, result = release_zip(files)
        require(result[0] == gba_sounds[game]["folder"], "Unexpected package identity for " + game)
        prepared.append((folder, files, archive, packed))
    require(prepared, "No supported GBA sets")
    write_gba_packages(prepared)


def mana_pack(source, covers, root, jobs):
    import gba_mana

    cover = (covers / "AVSE.png").read_bytes()
    release_gba_sets(gba_mana.build(source, cover, tag, jobs), root)


def gba_pack(source, covers, root):
    """Prepare loose VGM folders and flat VGZ archives for the supplied games."""
    prepared = []
    for code in ("AB4J", "BSKJ", "B3CJ"):
        capture = source / code
        if not capture.is_dir():
            continue
        entry = catalog["gba-" + code.lower()]
        game = entry["tracks"][0]["gd3"][2]
        folder = root / "Game Boy Advance" / game
        archive = root / "ZIP" / "Game Boy Advance" / (entry["folder"].replace(" ", "_") + ".zip")
        require(not folder.exists() and not archive.exists(), f"Output already exists for {code}")
        files = gba_files(capture, entry, covers / (code + ".png"))
        packed, result = release_zip(files)
        require(result == (entry["folder"], len(entry["tracks"])), "Unexpected package identity")
        prepared.append((folder, files, archive, packed))
    require(prepared, "Expected one or more GBA capture directories under the source path")
    write_gba_packages(prepared)


def write_gba_packages(prepared):
    for folder, files, archive, packed in prepared:
        folder.mkdir(parents=True)
        for name, data in files.items():
            (folder / name).write_bytes(data)
        archive.parent.mkdir(parents=True, exist_ok=True)
        with archive.open("xb") as f:
            f.write(packed)
        print(archive, sha(packed))


def extract(kind, path, out):
    key = kind.split("-")[0]
    rom = read_input(key, path)
    require(not out.exists(), "Choose a new output directory")
    if key in ("ffs", "gga3"):
        import gamegear

        it = gamegear.dump(key, rom, catalog[key]["tracks"])
    elif key in ("ct", "ff", "kots", "touhou4", "touhou5"):
        import xgm

        it = xgm.dump(key, rom)
    elif key == "cho":
        import cho

        it = cho.dump(rom, kind == "cho-arranged")
    else:
        import msx

        it = msx.dump(rom, key == "lag")
    songs = catalog[kind]["tracks"]
    byid = {t["id"]: t for t in songs}
    files = {}
    headers = {}
    for i, b in it:
        tr = byid[i]
        files[tr["filename"]] = gzip.compress(write_track(b, tr), 9, mtime=0)
        headers[i] = b[:64]
    require(len(files) == len(songs), "Missing tracks")
    playlist = "".join(t["filename"] + "\r\n" for t in songs).encode("ascii")
    stem = catalog[kind]["folder"]
    if key in ("kots", "touhou4", "touhou5"):
        import package_txt

        stem = songs[0]["gd3"][2]
        rows = [(t["filename"], headers[t["id"]]) for t in songs]
        files[stem + ".txt"] = package_txt.render(key, stem, rows)
        extras = catalog[kind]["extras"]
        require(sha(files[stem + ".txt"]) == extras[stem + ".txt"], "TXT differs")
        require(sha(playlist) == extras[stem + ".m3u"], "Playlist differs")
    files[stem + ".m3u"] = playlist
    out.mkdir(parents=True)
    for name, b in files.items():
        (out / name).write_bytes(b)
    print(f"{kind}: {len(songs)} verified VGZ files in {out}")


def sound_digest(files):
    """Bind every name, decoded VGM including GD3, and original attachment."""
    digest = hashlib.sha256()
    for name, content in files:
        digest.update(name.encode("ascii") + b"\0")
        digest.update(hashlib.sha256(content).digest())
    return digest.hexdigest()


def verify(z, *, forum=False):
    names = z.namelist()
    limit = 160 if "Mother 3.m3u" in names and "Mother 3" in gba_sounds else 64
    require(sum(x.file_size for x in z.infolist()) < limit * 1024**2, "ZIP too large")
    require(len(names) == len(set(names)), "Duplicate ZIP names")
    has_cover = "Cover.jpg" in names
    require(not (forum and has_cover), "Remove Cover.jpg for the forum layout")
    # The 2025 If archive has a wrapper directory. Accept it only for that
    # exact set. Historical packages can have multiple images and non-ASCII TXT.
    for key, entry in historical.items():
        prefix = "If (FM Towns)/" if key == "If_FM_Towns_2025" and "If (FM Towns)/" in names else ""
        expected = {prefix + name for name in entry["members"]}
        if prefix:
            expected.add(prefix)
        if expected != set(names):
            continue
        # Accept either complete edition. Mixing tracks from the two is invalid.
        members = entry["members"]
        actual = {name: sha(z.read(prefix + name)) for name in members}
        if actual == members or actual == {**members, **entry.get("credit_revision", {})}:
            if prefix:
                require(not z.read(prefix), "Unexpected directory data")
            return key, entry["count"]
    require(
        all("/" not in n and "\\" not in n and n.isascii() for n in names),
        "Invalid ZIP names",
    )

    def single(ext):
        hits = [n for n in names if n.lower().endswith(ext)]
        require(len(hits) == 1, "Expected one " + ext)
        return z.read(hits[0])

    has_png = any(n.lower().endswith(".png") for n in names)
    if has_png:
        require(single(".png").startswith(b"\x89PNG\r\n\x1a\n"), "Bad PNG")
    single(".txt").decode("ascii")
    playlist = single(".m3u").decode("ascii").splitlines()
    require(
        sorted(n for n in names if n.endswith(".vgz")) == playlist
        and len(names) == len(playlist) + 2 + has_png + has_cover,
        "Unexpected files or playlist order",
    )
    for name, entry in gba_sounds.items():
        if name + ".m3u" in names:
            require(len(playlist) == entry["count"] and has_png, "Incomplete GBA sound pack")
            digest = sound_digest((n, decode(z.read(n))[0] if n.endswith(".vgz") else z.read(n))
                                  for n in sorted(names))
            require(digest == entry["sha256"], "Unexpected GBA sound pack content")
            return entry["folder"], entry["count"]
    # The optional booklet image is distinct from the required screenshot.
    cover_digest = sha(z.read("Cover.jpg")) if has_cover else None
    candidates = [
        v for v in (*catalog.values(), *n64_catalog.values(), *md_catalog.values(), *nes_catalog.values())
        if v.get("screenshot", True) == has_png
        and (not has_cover or v.get("cover_sha256") == cover_digest)
        and [t["filename"] for t in v["tracks"]] == playlist
        and all(
            name in names and sha(z.read(name)) == digest
            for name, digest in v.get("extras", {}).items()
        )
    ]
    require(candidates, "No catalog entry matches the playlist and attachments")
    for n, name in enumerate(playlist):
        data = z.read(name)
        b, h = decode(data)
        dig = sha(b)
        candidates = [
            v
            for v in candidates
            if (not v.get("require_gzip") or data.startswith(b"\x1f\x8b"))
            and v["tracks"][n]["sha256"] == dig and v["tracks"][n]["gd3"] == h
        ]
        require(candidates, "Unexpected order, title or content: " + name)
    require(len(candidates) == 1, "Unrecognized package")
    entry = candidates[0]
    # Missing art in an old manifest must never make a Game Gear release complete.
    if entry["folder"].endswith(" (Game Gear)"):
        png = single(".png")
        require(len(png) >= 33 and png[8:16] == b"\x00\x00\x00\rIHDR"
                and struct.unpack_from(">II", png, 16) == (160, 144),
                "Expected a native 160x144 Game Gear screenshot")
        name = next(n for n in names if n.lower().endswith(".png"))
        require(entry.get("extras", {}).get(name) == sha(png),
                "Unverified Game Gear screenshot")
    return entry["folder"], len(playlist)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(required=True, dest="action")
    e = sub.add_parser("extract", help="Export a supported local game image")
    e.add_argument(
        "kind", choices=["lag", "lilly", "cho-original", "cho-arranged", "ct", "ff", "ffs", "gga3",
                         "kots", "touhou4", "touhou5"]
    )
    e.add_argument("image", type=Path)
    e.add_argument("output", type=Path)
    v = sub.add_parser("verify", help="Check release packages against the catalog")
    v.add_argument("--forum", action="store_true", help="Reject the optional Cover.jpg")
    v.add_argument("archives", type=Path, nargs="+")
    p = sub.add_parser("pack", help="Repack a verified release folder")
    p.add_argument("--forum", action="store_true", help="Omit a registered Cover.jpg")
    p.add_argument("folder", type=Path)
    p.add_argument("output", type=Path)
    i = sub.add_parser("inspect", help="Print GD3 and sample counts as JSON")
    i.add_argument("file", type=Path)
    g = sub.add_parser("gba", help="Convert supported Swordcraft Story GSF sets to YMZ280B + DMG")
    g.add_argument("source", type=Path, help="GSF .7z, folder of .7z sets or extracted GSF folder")
    g.add_argument("output", type=Path)
    g.add_argument("--jobs", type=int, default=1, help="Concurrent tracks")
    g.add_argument("--track", type=int, help="Only the numbered entry in the playlist")
    gp = sub.add_parser("gba-pack", help="Build verified GBA working folders and release ZIPs")
    gp.add_argument("source", type=Path, help="Parent of the complete GBA capture sets")
    gp.add_argument("covers", type=Path, help="Folder of Japanese title screens named by game code")
    gp.add_argument("root", type=Path, help="Parent of Game Boy Advance and ZIP folders")
    se = sub.add_parser("gba-se", help="Build verified GBA sound effect and voice ZIPs")
    se.add_argument("source", type=Path, help="Supported full GBA cartridge image or ZIP")
    se.add_argument("covers", type=Path, help="Folder of Japanese title screens named by game code")
    se.add_argument("root", type=Path, help="Parent of ZIP/Game Boy Advance")
    se.add_argument("--jobs", type=int, default=1)
    mana = sub.add_parser("gba-mana", help="Build Sword of Mana music and extra sounds from AVSE GSF")
    mana.add_argument("source", type=Path, help="US GSF archive or extracted folder including !playlist.m3u")
    mana.add_argument("covers", type=Path, help="Directory containing the AVSE.png title screen")
    mana.add_argument("root", type=Path, help="Parent of Game Boy Advance and ZIP folders")
    mana.add_argument("--jobs", type=int, default=1)
    selection = sub.add_parser("gba-selection", help="Check both editions and write the GBA selection playlist")
    selection.add_argument("root", type=Path, help="Parent of Game Boy Advance and ZIP folders")
    gba_sets = {
        "golden": "Golden Sun and The Lost Age",
        "sting": "Riviera and Yggdra Union",
        "vacation": "Magical Vacation",
        "castlevania": "Aria of Sorrow, Circle of the Moon and Harmony of Dissonance",
        "zero": "Mega Man Zero 1-4",
        "rescue": "Pokemon Mystery Dungeon - Red Rescue Team",
        "iridion": "Iridion II and its title variations",
        "mother": "Mother 3",
        "ffta": "Final Fantasy Tactics Advance",
        "capcom": "Final Fight One and seven Mega Man sets",
        "ff": "Final Fantasy I & II, IV, V and VI Advance",
        "pokemon": "Pokemon Emerald, LeafGreen, Sapphire and Pinball",
        "mother12": "Mother 1+2",
        "mother-extra": "Additional selections from the two Mother 3 sets",
        "iridion3d": "Iridion 3D",
    }
    for action, label in gba_sets.items():
        command = sub.add_parser("gba-" + action, help="Build " + label + " from GSF")
        command.add_argument("source", type=Path, help="GSF input")
        command.add_argument("covers", type=Path, help="Directory of title screens by game code")
        command.add_argument("root", type=Path, help="Parent of Game Boy Advance and ZIP folders")
        command.add_argument("--jobs", type=int, default=1)
    args = parser.parse_args()
    if args.action == "gba-mana":
        mana_pack(args.source, args.covers, args.root, args.jobs)
    elif args.action == "gba-selection":
        import gba_selection
        gba_selection.assemble(args.root, gba_sounds, verify)
    elif args.action in ("gba-sting", "gba-zero"):
        module = import_module(args.action.replace("-", "_"))
        module.run(args.source, args.covers, args.root, args.jobs, tag, release_zip, write_gba_packages)
    elif args.action.startswith("gba-") and args.action[4:] in gba_sets:
        module = import_module(args.action.replace("-", "_"))
        cover = {"gba-vacation": "AMVJ.png", "gba-rescue": "B24J.png"}.get(args.action)
        covers = (args.covers / cover).read_bytes() if cover else args.covers
        release_gba_sets(module.build(args.source, covers, tag, args.jobs), args.root)
    elif args.action == "gba-se":
        gba_se_pack(args.source, args.covers, args.root, args.jobs)
    elif args.action == "gba-pack":
        gba_pack(args.source, args.covers, args.root)
    elif args.action == "gba":
        import gba
        gba.run(args.source, args.output, args.jobs, args.track)
    elif args.action == "extract":
        require(__debug__, "Run Python without -O")
        extract(args.kind, args.image, args.output)
    elif args.action == "verify":
        for path in args.archives:
            with zipfile.ZipFile(path) as z:
                print(*verify(z, forum=args.forum))
    elif args.action == "pack":
        files = {}
        for path in args.folder.iterdir():
            require(path.is_file() and not path.is_symlink(), "Unexpected path")
            files[path.name] = path.read_bytes()
        packed, result = release_zip(files, forum=args.forum)
        with args.output.open("xb") as f:
            f.write(packed)
        print(*result)
    else:
        b, fields = decode(args.file.read_bytes())
        names = [
            "title",
            "title_local",
            "game",
            "game_local",
            "system",
            "system_local",
            "artist",
            "artist_local",
            "date",
            "creator",
            "notes",
        ]
        print(
            json.dumps(
                dict(zip(names, fields))
                | {
                    "samples": struct.unpack_from("<I", b, 24)[0],
                    "loop_samples": struct.unpack_from("<I", b, 32)[0],
                },
                indent=2,
            )
        )


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, zipfile.BadZipFile, KeyError, struct.error) as exc:
        sys.exit(f"vgmkit: {exc}")
