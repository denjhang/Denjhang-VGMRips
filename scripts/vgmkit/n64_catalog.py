"""Register both finished Nintendo 64 archives for VGMKit pack and verify.

    python -B scripts/vgmkit/n64_catalog.py OGRE_ZIP RIDGE_ZIP

Only run this when preparing a new release. Normal verification reads the
saved manifest and never regenerates hashes from the package under test.
"""
import argparse
import json
from pathlib import Path
import runpy
import struct
import zipfile
import zlib


# Each playlist fingerprint covers the sorted miniUSF stems with .vgz
# extensions joined by a single LF, with no trailing LF. The Japanese
# Ogre Battle 64 set retains the numbering 01-56, 58-61, 91.
SETS = {
    "Ogre Battle 64 - Person of Lordly Caliber": (
        "Ogre Battle 64: Person of Lordly Caliber", 32006, 61,
        "b351509937025086a0219d82177a2a70b074387df31a69a254510132fbd98049"),
    "Ridge Racer 64": (
        "RR64: Ridge Racer 64", 22047, 12,
        "2710003131016b4fce7c6b39d31949ad67ac59d9446c1ca690744d5711d3acaf"),
}

# Unmodified N64 Named_Titles captures, checked against the source editions.
SCREENS = {
    "Ogre Battle 64 - Person of Lordly Caliber": (
        "NOBJ", "Japan, Rev 1", "a83983b045204432959646bb2f4776695c8c77a52cc68d3526df7becd50592b7"),
    "Ridge Racer 64": (
        "NRZE", "USA", "c607a867f84e120b67c69790861b1172b259317f1042e579bc4e7595f006d474"),
}


def register(kit, archive, folder):
    game, rate, count, playlist_hash = SETS[folder]
    require, sha = kit["require"], kit["sha"]
    stem = folder + " (Nintendo 64)"
    extras = [stem + ext for ext in (".m3u", ".png", ".txt")]
    names = archive.namelist()
    require(sum(i.file_size for i in archive.infolist()) < 64 * 1024**2, "ZIP too large")
    require(len(names) == len(set(names)) == count + 3, "Incorrect or duplicate members")
    playlist = archive.read(extras[0]).decode("ascii").splitlines()
    require(len(playlist) == count and sha("\n".join(playlist).encode("ascii")) == playlist_hash,
            f"Unexpected playlist for {folder}")
    require(set(names) == set(playlist + extras), "Unexpected filenames or attachments")
    require(sha(archive.read(extras[1])) == SCREENS[folder][2], "Incorrect N64 title screenshot")
    require(archive.read(extras[2]).decode("ascii").strip(), "Missing release notes")
    tracks = []
    for name in playlist:
        data = archive.read(name)
        require(data.startswith(b"\x1f\x8b"), "Expected gzip: " + name)
        raw, gd3 = kit["decode"](data)
        require(len(raw) >= 0x100 and struct.unpack_from("<I", raw, 0xB8)[0] == rate * 512
                and struct.unpack_from("<I", raw, 0x18)[0] > 0, "Bad SCSP header: " + name)
        require(gd3[0] == name[3:-4] and gd3[2] == game and gd3[4] == "Nintendo 64"
                and gd3[9] == "Denjhang", "Unexpected GD3: " + name)
        tracks.append(dict(id=int(name[:2]), filename=name, gd3=gd3, sha256=sha(raw)))
    return dict(folder=folder, require_gzip=True, tracks=tracks,
                extras={name: sha(archive.read(name)) for name in extras})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archives", nargs=2, type=Path)
    args = parser.parse_args()
    kit = runpy.run_path(str(Path(__file__).with_name("__main__.py")))
    paths = {p.name: p for p in args.archives}
    expected = {folder.replace(" ", "_") + "_(Nintendo_64).zip": folder for folder in SETS}
    if paths.keys() != expected.keys():
        parser.error("Expected both " + " and ".join(expected))
    # Use the normal forum verifier on the proposed entries before publication.
    # This dictionary is private to this invocation of the registration script.
    proposed = kit["n64_catalog"]
    proposed.clear()
    for filename, folder in expected.items():
        with zipfile.ZipFile(paths[filename]) as archive:
            proposed[folder] = register(kit, archive, folder)
            result = kit["verify"](archive, forum=True)
            kit["require"](result == (folder, SETS[folder][2]), "Incorrect package identity")
            print(*result)
    path = Path(__file__).with_name("n64_catalog.json")
    content = json.dumps(proposed, ensure_ascii=False, indent=2).encode("utf8") + b"\n"
    if not path.exists() or path.read_bytes() != content:
        tmp = path.with_suffix(".json.tmp")
        with tmp.open("xb") as stream:
            stream.write(content)
        tmp.replace(path)
    print(path, kit["sha"](content))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError, zipfile.BadZipFile, EOFError, zlib.error) as exc:
        raise SystemExit(str(exc))
