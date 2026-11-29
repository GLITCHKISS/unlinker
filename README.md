# Unlinker

Unpacks the `LINKDATA.idx` / `LINKDATA.bin` archive from **Hyrule Warriors Legends** (Nintendo 3DS) into individual files, sorted by type.

- One Python file, no dependencies (Python 3.8+)
- Unpacks nested Koei Tecmo containers, but leaves data tables whole instead of shredding them
- Labels files by type (textures, models, animations, voice clips, data tables and more)
- Writes a `manifest.csv` recording where every file came from, so the archive can be rebuilt later

## What's inside LINKDATA

From the USA release (`CTR-P-BZHE`): 13,406 index entries become 69,365 files.

![File types extracted from LINKDATA](docs/file-types.png)

| Type | Files | Size | What it is |
|---|---:|---:|---|
| `.g1t` | 5,579 | 354 MB | Textures |
| `.xl` | 39,039 | 116 MB | Data tables (stats, parameters) |
| `.g2a` | 11,044 | 81 MB | Animations |
| `.mdlk` | 316 | 70 MB | Model link/pack data |
| `.g1m` | 1,033 | 62 MB | 3D models |
| `.wiivoice` | 1,179 | 28 MB | Voice clips |
| `.g1fx`, `.g1em` | 1,712 | 21 MB | Effects |
| `.sarc` | 58 | 15 MB | Nintendo archives (probably UI/layout) |
| `.bin` | 9,392 | 178 MB | Unidentified |
| `.jpg`, `.smdh`, `.kps`, `.shbin` | 13 | <1 MB | Images, icons, post-effects, shaders |

## Usage

### 1. Get the RomFS out of your `.3ds` file

Unlinker needs the game's RomFS folder, which contains `LINKDATA.idx` and `LINKDATA.bin`. If your `.3ds` dump is **decrypted**, [CTRTool](https://github.com/3DSGuy/Project_CTR/releases) can extract it in one command:

```
ctrtool -n 0 --romfsdir=romfs "Hyrule Warriors Legends (USA).3ds"
```

### 2. Run Unlinker

```
python unlinker.py romfs linkdata
```

That takes about a minute and writes roughly 920 MB.

## Output layout

The archive stores no file names, so files are named by their index:

```
linkdata/
  00010.g1t             a plain top-level entry
  00003/                entry 3 was a container...
    0000.g1m            ...and these are its contents
    0001.g1t
  manifest.csv          path, parent, offset, size, kind, type for every entry
```

## Format notes

**`LINKDATA.idx`** is a list of `u32 size, u32 offset` pairs (little-endian), 8 bytes per entry. Files sit back to back in `LINKDATA.bin` with no compression. About 5,000 index slots are empty (size 0).

**Containers.** Many entries are simple Koei Tecmo packs, sometimes nested several levels deep:

| Kind | Layout | Seen as |
|---|---|---|
| pairs | `u32 count`, then `count` × (`u32 offset`, `u32 size`), then data | little- and big-endian |
| sizes | `u32 count`, then `count` × `u32 size`, padding, then data back to back | little- and big-endian |

Some data tables start with the same count-plus-offsets shape, so a container is only unpacked when a recognized file type sits somewhere inside it. Everything else is written out whole.

**File types** are detected from magic bytes at the start of each file. Koei Tecmo's `G1*` formats store their magic byte-reversed on little-endian platforms (`GT1G` for G1T, `_M1G` for G1M).

## Limitations

- These are Koei Tecmo's own formats, and Unlinker only unpacks them. Viewing textures, models or audio needs separate converters.
- About 178 MB is still unidentified. The largest piece (`00077.bin`, 41 MB) and a group of ~4 MB entries share a big-endian layout that isn't decoded yet.
- Extraction only, for now. The manifest has everything a repacker needs, but there isn't one yet.
- Only tested on the USA release.

## Legal

Unlinker contains no game code or data. You need your own legally dumped copy of the game. Not affiliated with or endorsed by Nintendo or Koei Tecmo.

## License

[MIT](LICENSE)
