"""Build flat VGZ releases and equivalent VGM player folders for the local N64 sets."""
import argparse
import gzip
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import struct
from textwrap import wrap
from zipfile import ZIP_STORED, ZipFile, ZipInfo

from ob64 import PROBE, ROOT, GAME
from n64_catalog import SCREENS
from package_txt import song_list

SYSTEM = "Nintendo 64"
RIDGE = "Ridge Racer 64"
SETS = {GAME: (PROBE/"ogre-set/final", [*range(1,57),58,59,60,61,91]),
        RIDGE: (PROBE/"ridge-investigate/final", list(range(1,13)))}
IMAGES = ROOT/"local/archives/N64-title-screens"


def ascii_text(lines):
    return ("\r\n".join(lines)+"\r\n").encode("ascii")


def notes(game, songs, artwork):
    if game == GAME:
        header = [
            "Game name:           Ogre Battle 64",
            "                     Person of Lordly Caliber",
            "System:              Nintendo 64",
            "Sound hardware:      YMF292 (SCSP)",
            "",
            "Music authors:       Hayato Matsuo, Masaharu Iwata,",
            "                     Hitoshi Sakimoto",
            "Game developer:      Quest",
            "Game publisher:      Nintendo",
            "Game release date:   1999-07-14 (Japan)"]
        paragraphs = [
            "Source: Japanese USF set by zoopd. Adam Gashlin (hcs) supplied the timings, "
            "titles and tags. Turok217 revised the timings and music credits.",
            "The original numbering is preserved. The set omits OST track 57 (Graceful) "
            "and includes Quest Logo at 91.",
            "The N64 driver controls the notes, pitches, levels and room sends. Each log "
            "loads a separate instrument bank into a single YMF292. The SCSP plays "
            "the instruments and runs the reverb in real time. Sample rates, levels "
            "and stereo positions are adapted to the SCSP.",
            "Use a player with SCSP DSP enabled. For in_vgm 0.52.1 set SCSP Bypass DSP "
            "to 0x00 in the ChipOpts section. Bypassing the DSP removes the room "
            "return, including the effect-only notes in track 05.",
            "Track 01 includes one extra second for the release. Other tracks use the "
            "source timings, including any tagged fades. The logs play once."]
    else:
        header = [
            "Game name:           Ridge Racer 64",
            "System:              Nintendo 64",
            "Sound hardware:      YMF292 (SCSP)",
            "",
            "Music authors:       Keith Arem (01-11),",
            "                     Lawrence Schwelder (12)",
            "Game developer:      Nintendo Software Technology",
            "Game publisher:      Nintendo",
            "Game release date:   2000-02-14 (USA)"]
        paragraphs = [
            "Source: USF set by Josh W., tagged by Koji. Track titles and individual "
            "music credits follow the source tags.",
            "The game streams a single ADPCM music part at 22,047 Hz. Nine SCSP "
            "slots reproduce both channels, including the small level difference. "
            "All slots restart together at intervals of 512 frames or less to "
            "keep the audio synchronized when seeking.",
            "Version 1.01 reduces the playback gain by about 9 dB for headroom "
            "with equalizers and other effects. The bank preserves the original "
            "source samples. Some peaks are already flattened in the N64 mix.",
            "The short opening cues play once. Tracks 03-12 reuse the repeated "
            "section from the sample bank and include the final fade. Playback "
            "ends at the tagged time."]
    lines = ["*"*47, "* VGM music package                           *",
             "* http://vgmrips.net/                         *", "*"*47, *header,
             "", "Package created by:  Denjhang", "Package version:     " + ("1.01" if game == RIDGE else "1.00"),
             "", "Music in USF track order", *song_list(songs), "", "", "Notes:", ""]
    for p in paragraphs+[artwork]:
        lines.extend(wrap(p, 65,break_on_hyphens=False)+[""])
    return ascii_text(lines)


def build(game, dest, images):
    folder, numbers = SETS[game]
    base = f"{game} ({SYSTEM})"
    paths = sorted(folder.glob("*.vgz"))
    if [int(p.name[:2]) for p in paths] != numbers:
        raise ValueError(f"Incomplete set: {folder}")
    vgz = {p.name:p.read_bytes() for p in paths}
    logs = {}
    for p in paths:
        raw = gzip.decompress(vgz[p.name])
        if raw != p.with_suffix(".vgm").read_bytes() or raw[:4]!=b"Vgm ":
            raise ValueError(p)
        if (struct.unpack_from("<I", raw, 4)[0]+4 != len(raw)
                or not struct.unpack_from("<I", raw, 0xb8)[0]):
            raise ValueError(f"Bad VGM size or clock: {p}")
        logs[p.stem+".vgm"] = raw
    code, region, expected = SCREENS[game]
    image = (images/(code+".png")).read_bytes()
    if sha256(image).hexdigest() != expected:
        raise ValueError(f"Expected the original {code} title screen ({region})")
    caption = f"Title screen: Nintendo 64 ({region}), from Libretro Named_Titles. The PNG is unmodified."
    extra = {base+".txt":notes(game,list(logs.items()),caption), base+".png":image}
    packed = {**vgz, **extra, base+".m3u":ascii_text(vgz)}
    unpacked = {**logs, **extra, base+".m3u":ascii_text(logs)}
    if sum(map(len,packed.values()))>=64*1024**2:
        raise ValueError("Package exceeds the project size limit")
    stream = BytesIO()
    with ZipFile(stream, "w", ZIP_STORED) as z:
        for name,data in packed.items():
            if not name.isascii() or "/" in name or "\\" in name:
                raise ValueError(name)
            info = ZipInfo(name,(2026,12,31,0,0,0))
            z.writestr(info, data)
    with ZipFile(stream) as z:
        if z.testzip() or z.namelist()!=list(packed) or any(z.read(n)!=b for n,b in packed.items()):
            raise ValueError("Release verification failed")
    album = dest/SYSTEM/game
    archive = dest/"ZIP"/SYSTEM/(base.replace(" ","_")+".zip")
    album.mkdir(exist_ok=True,parents=True)
    archive.parent.mkdir(exist_ok=True,parents=True)
    for name,b in unpacked.items():
        p=album/name
        if p.exists() and p.read_bytes()!=b:
            backup = PROBE/"before-n64-release"/game/(sha256(p.read_bytes()).hexdigest()[:12]+"-"+p.name)
            backup.parent.mkdir(exist_ok=True,parents=True)
            if not backup.exists():
                backup.write_bytes(p.read_bytes())
        p.write_bytes(b)
    tmp=archive.with_suffix(".zip.tmp")
    tmp.write_bytes(stream.getvalue())
    tmp.replace(archive)
    print(archive,len(vgz),archive.stat().st_size,sha256(archive.read_bytes()).hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,default=ROOT/"VGM")
    parser.add_argument("--images",type=Path,default=IMAGES)
    parser.add_argument("--game",choices=SETS)
    args = parser.parse_args()
    for game in [args.game] if args.game else SETS:
        build(game,args.out,args.images)
