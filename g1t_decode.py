#!/usr/bin/env python3
"""Decode Koei Tecmo G1T textures from Hyrule Warriors Legends (3DS) to PNG.

3DS (platform 5) format codes, worked out from bytes-per-pixel and visual checks:
  0x09 RGBA8   0x45 RGB8   0x47 ETC1   0x48 ETC1A4   0x18 L8
  (0x44 is a 4 bpp format that is not decoded yet)
Pixel data uses the PICA200 layout: 8x8 tiles in row order, Morton order inside
a tile (ETC1 blocks: 4 per tile in Z order), rows stored bottom-up.

Requires numpy and Pillow.
"""
import argparse
import os
import struct

import numpy as np
from PIL import Image

ETC1_TABLES = np.array([
    [2, 8, -2, -8], [5, 17, -5, -17], [9, 29, -9, -29], [13, 42, -13, -42],
    [18, 60, -18, -60], [24, 80, -24, -80], [33, 106, -33, -106], [47, 183, -47, -183],
], dtype=np.int32)

FORMATS = {0x09: "rgba8", 0x45: "rgb8", 0x47: "etc1", 0x48: "etc1a4", 0x18: "l8"}


def parse_g1t(data):
    """Return a list of texture headers (index, mips, fmt, w, h, data_off, platform)."""
    e = "<" if data[:4] == b"GT1G" else ">"
    _, _, _, toff, ntex, plat, _ = struct.unpack_from(e + "4s4sIIIII", data, 0)
    offs = struct.unpack_from(f"{e}{ntex}I", data, toff)
    texs = []
    for i, o in enumerate(offs):
        p = toff + o
        h = data[p:p + 8]
        hdr = 8 + (struct.unpack_from(e + "I", data, p + 8)[0] if h[7] else 0)
        texs.append(dict(index=i, mips=max(1, h[0] >> 4), fmt=h[1],
                         w=1 << (h[2] & 0xF), h=1 << (h[2] >> 4),
                         data_off=p + hdr, platform=plat))
    return texs


def _morton_tables():
    xs, ys = np.zeros(64, np.int32), np.zeros(64, np.int32)
    for i in range(64):
        xs[i] = (i & 1) | ((i >> 1) & 2) | ((i >> 2) & 4)
        ys[i] = ((i >> 1) & 1) | ((i >> 2) & 2) | ((i >> 3) & 4)
    return xs, ys


MX, MY = _morton_tables()


def untile_pixels(px, w, h):
    """px: (w*h, C) in PICA tile order -> (h, w, C) image, top row first."""
    c = px.shape[1]
    tw, th = w // 8, h // 8
    tiles = px.reshape(th, tw, 64, c)
    img = np.zeros((h, w, c), px.dtype)
    for ty in range(th):
        for tx in range(tw):
            img[ty * 8 + MY, tx * 8 + MX] = tiles[ty, tx]
    return img[::-1]


def decode_etc1_blocks(words):
    """words: uint64 array of ETC1 blocks -> (n, 4, 4, 3) uint8 [block, y, x, rgb]."""
    hi = (words >> np.uint64(32)).astype(np.uint32)
    lo = (words & np.uint64(0xFFFFFFFF)).astype(np.uint32)
    diff = (hi >> 1) & 1
    flip = hi & 1
    t1 = (hi >> 5) & 7
    t2 = (hi >> 2) & 7

    def channel(shift):
        a4 = (hi >> (shift + 4)) & 0xF                       # individual mode
        b4 = (hi >> shift) & 0xF
        base = (hi >> (shift + 3)) & 0x1F                    # differential mode
        d = ((hi >> shift) & 7).astype(np.int32)
        d = np.where(d >= 4, d - 8, d)
        b5 = (base.astype(np.int32) + d) & 0x1F
        c1 = np.where(diff == 1, (base << 3) | (base >> 2), a4 * 17)
        c2 = np.where(diff == 1, (b5 << 3) | (b5 >> 2), b4 * 17)
        return c1.astype(np.int32), c2.astype(np.int32)

    r1, r2 = channel(24)
    g1, g2 = channel(16)
    b1, b2 = channel(8)
    base1 = np.stack([r1, g1, b1], -1)
    base2 = np.stack([r2, g2, b2], -1)

    out = np.zeros((words.shape[0], 4, 4, 3), np.uint8)
    for x in range(4):
        for y in range(4):
            bit = x * 4 + y
            idx = (((lo >> (bit + 16)) & 1) << 1) | ((lo >> bit) & 1)
            second = np.where(flip == 1, y >= 2, x >= 2)
            mod = ETC1_TABLES[np.where(second, t2, t1), idx]
            base = np.where(second[:, None], base2, base1)
            out[:, y, x] = np.clip(base + mod[:, None], 0, 255)
    return out


def decode_etc(raw, w, h, with_alpha):
    W, H = max(w, 8), max(h, 8)
    nblocks = (W // 4) * (H // 4)
    if with_alpha:
        arr = np.frombuffer(raw[:nblocks * 16], "<u8").reshape(-1, 2)
        alpha_words, color_words = arr[:, 0], arr[:, 1]
    else:
        color_words = np.frombuffer(raw[:nblocks * 8], "<u8")
    rgb = decode_etc1_blocks(color_words)
    if with_alpha:
        a = np.zeros((nblocks, 4, 4), np.uint8)
        for x in range(4):
            for y in range(4):
                shift = np.uint64(4 * (x * 4 + y))
                a[:, y, x] = ((alpha_words >> shift) & np.uint64(0xF)).astype(np.uint8) * 17
        blocks = np.concatenate([rgb, a[..., None]], -1)
    else:
        blocks = np.concatenate([rgb, np.full((nblocks, 4, 4, 1), 255, np.uint8)], -1)
    img = np.zeros((H, W, 4), np.uint8)
    k = 0
    for ty in range(0, H, 8):              # 8x8 tiles in row order,
        for tx in range(0, W, 8):          # 4 blocks per tile in Z order
            for ox, oy in ((0, 0), (4, 0), (0, 4), (4, 4)):
                img[ty + oy:ty + oy + 4, tx + ox:tx + ox + 4] = blocks[k]
                k += 1
    return img[::-1][H - h:, :w]


def decode_texture(data, tex):
    """Decode the top mip level of one texture to a PIL RGBA image."""
    kind = FORMATS.get(tex["fmt"])
    if kind is None or tex["platform"] != 5:
        raise ValueError(f"unsupported format 0x{tex['fmt']:02X} (platform {tex['platform']})")
    w, h = tex["w"], tex["h"]
    raw = data[tex["data_off"]:]
    if kind in ("etc1", "etc1a4"):
        return Image.fromarray(np.ascontiguousarray(decode_etc(raw, w, h, kind == "etc1a4")))
    W, H = max(w, 8), max(h, 8)
    n = W * H
    if kind == "rgba8":
        px = np.frombuffer(raw[:n * 4], np.uint8).reshape(n, 4)[:, ::-1]   # ABGR -> RGBA
    elif kind == "rgb8":
        px = np.frombuffer(raw[:n * 3], np.uint8).reshape(n, 3)[:, ::-1]   # BGR -> RGB
        px = np.concatenate([px, np.full((n, 1), 255, np.uint8)], 1)
    else:  # l8
        lum = np.frombuffer(raw[:n], np.uint8).reshape(n, 1)
        px = np.concatenate([lum, lum, lum, np.full((n, 1), 255, np.uint8)], 1)
    img = untile_pixels(np.ascontiguousarray(px), W, H)
    return Image.fromarray(np.ascontiguousarray(img[H - h:, :w]))


def main():
    ap = argparse.ArgumentParser(description="Decode a Hyrule Warriors Legends (3DS) .g1t file to PNGs.")
    ap.add_argument("g1t", help="input .g1t file")
    ap.add_argument("output", help="folder to write PNGs into")
    args = ap.parse_args()
    os.makedirs(args.output, exist_ok=True)
    data = open(args.g1t, "rb").read()
    base = os.path.splitext(os.path.basename(args.g1t))[0]
    for tex in parse_g1t(data):
        try:
            img = decode_texture(data, tex)
        except ValueError as exc:
            print(f"  skip #{tex['index']}: {exc}")
            continue
        out = os.path.join(args.output, f"{base}_{tex['index']:03d}.png")
        img.save(out)
        print(f"  {out}  {tex['w']}x{tex['h']} {FORMATS[tex['fmt']]}")


if __name__ == "__main__":
    main()
