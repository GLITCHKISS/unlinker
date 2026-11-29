#!/usr/bin/env python3
"""Unlinker: unpack Hyrule Warriors Legends (3DS) LINKDATA.idx / LINKDATA.bin.

LINKDATA.idx : N x (u32 size, u32 offset), little-endian. Files are stored
               back to back in LINKDATA.bin, uncompressed.

Many entries are themselves simple Koei Tecmo containers, unpacked recursively:
  "pairs" pack : u32 count, count x (u32 offset, u32 size), then data
                 (seen in both little- and big-endian)
  "sizes" pack : u32 count, count x u32 size, padding, then data back to back

A container is only unpacked when a recognised file type sits somewhere inside
it; data tables that merely look like containers are kept whole.

Output layout (index numbers, since the archive stores no names):
  <out>/00010.g1t            plain top-level entry
  <out>/00003/0000.g1m       entry 3 was a container; its children
  <out>/manifest.csv         every entry: path, parent, offset, size, kind, type
"""
import argparse
import csv
import os
import struct
import sys
from collections import Counter

__version__ = "1.0.0"

MAX_DEPTH = 6

MAGICS = [
    (b"GT1G", "g1t"), (b"G1TG", "g1t"),
    (b"_M1G", "g1m"), (b"G1M_", "g1m"),
    (b"_A1G", "g1a"), (b"G1A_", "g1a"),
    (b"_A2G", "g2a"), (b"G2A_", "g2a"),
    (b"_L1G", "g1l"), (b"G1L_", "g1l"),
    (b"_H1G", "g1h"), (b"G1H_", "g1h"),
    (b"_S1G", "g1s"), (b"G1S_", "g1s"),
    (b"OC1G", "g1co"), (b"G1CO", "g1co"),
    (b"ME1G", "g1em"), (b"G1EM", "g1em"),
    (b"XF1G", "g1fx"), (b"G1FX", "g1fx"),
    (b"RSTK", "ktsr"), (b"KTSR", "ktsr"),
    (b"KPS_", "kps"), (b"MDLK", "mdlk"),
    (b"XL\x13\x00", "xl"), (b"LX\x00\x13", "xl"),
    (b"SARC", "sarc"), (b"DVLB", "shbin"), (b"SMDH", "smdh"),
    (b"CGFX", "bcres"), (b"CWAV", "bcwav"), (b"CSTM", "bcstm"),
    (b"CSAR", "bcsar"), (b"BCH\x00", "bch"), (b"MsgStdBn", "msbt"),
    (b"MsgPrjBn", "msbp"), (b"Yaz0", "szs"), (b"RIFF", "wav"),
    (b"OggS", "ogg"), (b"\x89PNG", "png"), (b"\xff\xd8\xff", "jpg"),
    (b"WiiVoice", "wiivoice"),
]


def detect_ext(data):
    for magic, ext in MAGICS:
        if data.startswith(magic):
            return ext
    return "bin"


def parse_pairs_pack(data, endian):
    if len(data) < 12:
        return None
    n = struct.unpack_from(endian + "I", data, 0)[0]
    hdr = 4 + n * 8
    if n == 0 or n > 0x10000 or hdr > len(data):
        return None
    vals = struct.unpack_from(f"{endian}{n * 2}I", data, 4)
    subs = list(zip(vals[0::2], vals[1::2]))
    prev_end, first = hdr, None
    for off, size in subs:
        if size == 0:
            continue
        if off < prev_end or off + size > len(data):
            return None
        if first is None:
            first = off
        prev_end = off + size
    if first is None or first - hdr >= 0x800 or len(data) - prev_end >= 0x800:
        return None
    return subs


def parse_sizes_pack(data, endian):
    if len(data) < 12:
        return None
    n = struct.unpack_from(endian + "I", data, 0)[0]
    hdr = 4 + n * 4
    if n == 0 or n > 0x10000 or hdr > len(data):
        return None
    sizes = struct.unpack_from(f"{endian}{n}I", data, 4)
    if 0 in sizes:
        return None
    start = len(data) - sum(sizes)
    if start < hdr or start - hdr >= 0x100:
        return None
    subs, off = [], start
    for size in sizes:
        subs.append((off, size))
        off += size
    return subs


def parse_container(data):
    for kind, parser in (("pairs", parse_pairs_pack), ("sizes", parse_sizes_pack)):
        for endian, tag in (("<", "le"), (">", "be")):
            subs = parser(data, endian)
            if subs is not None:
                return f"{kind}-{tag}", subs
    return None


def build_tree(data, depth):
    """Return ("file", known) or ("pack", kind, [(off, size, subtree)], known)."""
    ext = detect_ext(data)
    if ext != "bin":
        return ("file", True)
    packed = parse_container(data) if depth < MAX_DEPTH else None
    if not packed:
        return ("file", False)
    kind, subs = packed
    children, known = [], False
    for off, size in subs:
        sub = build_tree(data[off:off + size], depth + 1) if size else ("file", False)
        known = known or sub[-1]
        children.append((off, size, sub))
    return ("pack", kind, children, known)


class Extractor:
    def __init__(self, out_dir):
        self.out_dir = out_dir
        self.rows = []
        self.types = Counter()
        self.files = 0
        self.bytes = 0

    def emit(self, data, rel_base, parent, offset, depth):
        tree = build_tree(data, depth)
        self.emit_tree(data, tree, rel_base, parent, offset)

    def emit_tree(self, data, tree, rel_base, parent, offset):
        # Only unpack containers that hold at least one recognised file somewhere
        # below them. Data tables that merely look like containers stay whole.
        if tree[0] == "pack" and tree[3]:
            _, kind, subs, _ = tree
            os.makedirs(os.path.join(self.out_dir, rel_base), exist_ok=True)
            self.rows.append([rel_base + "/", parent, offset, len(data), kind, "container"])
            self.types["(container " + kind + ")"] += 1
            width = max(4, len(str(len(subs) - 1)))
            for i, (off, size, child_tree) in enumerate(subs):
                child = f"{rel_base}/{i:0{width}d}"
                if size == 0:
                    self.rows.append([child, rel_base, off, 0, "empty", ""])
                    continue
                self.emit_tree(data[off:off + size], child_tree, child, rel_base, off)
            return
        ext = detect_ext(data)
        rel = f"{rel_base}.{ext}"
        with open(os.path.join(self.out_dir, rel), "wb") as fh:
            fh.write(data)
        self.rows.append([rel, parent, offset, len(data), "file", ext])
        self.types[ext] += 1
        self.files += 1
        self.bytes += len(data)


def main():
    ap = argparse.ArgumentParser(
        prog="unlinker",
        description="Unpack Hyrule Warriors Legends (3DS) LINKDATA.idx / LINKDATA.bin.")
    ap.add_argument("romfs", help="folder containing LINKDATA.idx and LINKDATA.bin")
    ap.add_argument("output", help="folder to extract into (created if missing)")
    ap.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    args = ap.parse_args()

    idx_path = os.path.join(args.romfs, "LINKDATA.idx")
    bin_path = os.path.join(args.romfs, "LINKDATA.bin")
    for p in (idx_path, bin_path):
        if not os.path.isfile(p):
            sys.exit(f"error: {p} not found")

    with open(idx_path, "rb") as fh:
        idx = fh.read()
    entries = [struct.unpack_from("<II", idx, i * 8) for i in range(len(idx) // 8)]
    os.makedirs(args.output, exist_ok=True)
    ex = Extractor(args.output)
    with open(bin_path, "rb") as bin_fh:
        for i, (size, off) in enumerate(entries):
            name = f"{i:05d}"
            if size == 0:
                ex.rows.append([name, "LINKDATA", off, 0, "empty", ""])
                continue
            bin_fh.seek(off)
            data = bin_fh.read(size)
            if len(data) != size:
                sys.exit(f"error: short read on entry {i}: wanted {size}, got {len(data)}")
            ex.emit(data, name, "LINKDATA", off, 0)
            if i % 1000 == 0:
                print(f"  entry {i}/{len(entries)}", flush=True)
    with open(os.path.join(args.output, "manifest.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["path", "parent", "offset", "size", "kind", "type"])
        w.writerows(ex.rows)
    print(f"done: {ex.files} files, {ex.bytes / 2**20:.1f} MB written to {args.output}")
    for t, c in ex.types.most_common():
        print(f"  {c:6d}  {t}")


if __name__ == "__main__":
    main()
