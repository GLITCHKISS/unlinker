# Unlinker

Unpacks the `LINKDATA.idx` / `LINKDATA.bin` archive from **Hyrule Warriors Legends** (Nintendo 3DS) into individual files sorted by type, then converts the textures to PNG and the models to OBJ.

- **`unlinker.py`** unpacks the archive. It's one Python file with no dependencies.
- **`g1t_decode.py`** decodes the game's G1T textures to PNG.
- **`g1m_export.py`** exports a G1M model and its textures to OBJ + MTL + PNG, which opens in Blender and most other 3D tools.
- **`obj_preview.py`** renders textured preview images of exported models.

The unpacker handles nested Koei Tecmo containers but keeps data tables whole instead of shredding them. It also writes a `manifest.csv` recording where every file came from, so the archive can be rebuilt later.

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

## Requirements

- Python 3.8+
- `unlinker.py` needs nothing else.
- The converters need numpy and Pillow: `pip install -r requirements.txt`

## Usage

### 1. Get the RomFS out of your `.3ds` file

Unlinker needs the game's RomFS folder, which contains `LINKDATA.idx` and `LINKDATA.bin`. If your `.3ds` dump is **decrypted**, [CTRTool](https://github.com/3DSGuy/Project_CTR/releases) can extract it in one command:

```
ctrtool -n 0 --romfsdir=romfs "Hyrule Warriors Legends (USA).3ds"
```

### 2. Unpack LINKDATA

```
python unlinker.py romfs linkdata
```

That takes about a minute and writes roughly 920 MB.

### 3. Convert textures and models

Each model is its own entry folder holding `0000.g1m` and its `.g1t` textures. In the USA release they sit between entries `01083` and `02464`. Many objects exist twice: a lighter in-game version and a more detailed one with higher-resolution textures. For example, entries `01672`–`01674` are Tetra's three flintlock pistols with 64×64 textures, and `02412`–`02414` are the same pistols with more geometry and 128×128 textures.

Export a model with its textures:

```
python g1m_export.py linkdata/01672 exports tetra_pistol
```

This writes `tetra_pistol.obj`, `tetra_pistol.mtl` and `tetra_pistol_tex0.png`. In Blender, use File → Import → Wavefront (.obj).

Decode every texture in a `.g1t` file to PNG:

```
python g1t_decode.py linkdata/01672/0001.g1t textures
```

Render a textured preview of one or more exported models (side, 3/4 and back views):

```
python obj_preview.py preview.png exports/tetra_pistol.obj
```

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

### LINKDATA

**`LINKDATA.idx`** is a list of `u32 size, u32 offset` pairs (little-endian), 8 bytes per entry. Files sit back to back in `LINKDATA.bin` with no compression. About 5,000 index slots are empty (size 0).

**Containers.** Many entries are simple Koei Tecmo packs, sometimes nested several levels deep:

| Kind | Layout | Seen as |
|---|---|---|
| pairs | `u32 count`, then `count` × (`u32 offset`, `u32 size`), then data | little- and big-endian |
| sizes | `u32 count`, then `count` × `u32 size`, padding, then data back to back | little- and big-endian |

Some data tables start with the same count-plus-offsets shape, so a container is only unpacked when a recognized file type sits somewhere inside it. Everything else is written out whole.

**File types** are detected from magic bytes at the start of each file. Koei Tecmo's `G1*` formats store their magic byte-reversed on little-endian platforms (`GT1G` for G1T, `_M1G` for G1M).

### G1T textures (3DS)

The 3DS textures are platform 5, version `0600`. Pixel data uses the 3DS GPU layout: 8×8 tiles in row order, Morton (Z) order inside each tile, rows stored bottom-up. ETC1 blocks are 64-bit little-endian words, four per tile in Z order.

| Code | Format | Textures |
|---|---|---:|
| `0x48` | ETC1A4 (ETC1 color plus 4-bit alpha) | 13,053 |
| `0x47` | ETC1 | 3,967 |
| `0x09` | RGBA8 (mostly normal maps) | 629 |
| `0x44` | 4 bpp, not decoded yet | 61 |
| `0x45` | RGB8 | 24 |
| `0x18` | L8 | 1 |

49 big-endian texture files are leftovers in the Wii U format (platform 9) and aren't decoded.

### G1M models (3DS)

The models are G1M version `0036` with G1MG geometry version `0044` and platform `3DS`. Positions, normals and UVs are 32-bit floats. Faces are triangle strips with 16-bit indices. Material slot 1 is the diffuse map. UVs use v=0 at the top of the image, so the exporter flips v for OBJ.

## Limitations

- **Textures:** format `0x44` and the leftover Wii U textures aren't decoded. Only the top mip level is exported.
- **Models:** the exporter writes static meshes from the first LOD. Skeletons are parsed, but skinning and animations (`.g2a`) aren't exported.
- **Unidentified data:** about 178 MB is still unidentified. The largest piece (`00077.bin`, 41 MB) and a group of ~4 MB entries share a big-endian layout that isn't decoded yet.
- **No repacker yet:** the manifest has everything a repacker needs, but there isn't one yet.
- **Tested release:** only tested on the USA release. Entry numbers may differ in other regions.

## Legal

Unlinker contains no game code or data. You need your own legally dumped copy of the game. Not affiliated with or endorsed by Nintendo or Koei Tecmo.

## License

[MIT](LICENSE)
