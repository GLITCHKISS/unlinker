"""Minimal parser for Koei Tecmo G1M models from Hyrule Warriors Legends (3DS).

Handles G1MG v0044 geometry (platform "3DS"): vertex buffers, attribute layouts,
index buffers (triangle strips or lists), submeshes, materials and LOD groups,
plus the G1MS skeleton (joint list only). Requires numpy.
"""
import struct

import numpy as np

# attribute data types -> (numpy dtype, components, normalise divisor)
DTYPES = {
    0x00: ("<f4", 1, None), 0x01: ("<f4", 2, None), 0x02: ("<f4", 3, None), 0x03: ("<f4", 4, None),
    0x05: ("u1", 4, None), 0x07: ("<u2", 4, None), 0x09: ("<u4", 4, None),
    0x0A: ("<f2", 2, None), 0x0B: ("<f2", 4, None), 0x0D: ("u1", 4, 255.0),
}
SEMANTICS = {0: "position", 1: "weight", 2: "bone", 3: "normal", 4: "psize", 5: "uv",
             6: "tangent", 7: "binormal", 10: "color"}


def read_chunks(d):
    """Return {chunk name: (offset, size)} for a G1M file."""
    _, _, _, hdr, _, n = struct.unpack_from("<4s4sIIII", d, 0)
    off, out = hdr, {}
    for _ in range(n):
        cm, _, cs = struct.unpack_from("<4s4sI", d, off)
        out[cm[::-1].decode("ascii", "replace")] = (off, cs)
        off += cs
    return out


def parse_skeleton(d, off):
    joint_off, _, njoints, nidx, _, _ = struct.unpack_from("<IIHHHH", d, off + 12)
    idx = struct.unpack_from(f"<{nidx}H", d, off + 28)
    joints = []
    for i in range(njoints):
        p = off + joint_off + i * 48
        sx, sy, sz, parent = struct.unpack_from("<3fi", d, p)
        qx, qy, qz, qw = struct.unpack_from("<4f", d, p + 16)
        px, py, pz = struct.unpack_from("<3f", d, p + 32)
        joints.append(dict(scale=(sx, sy, sz), parent=parent, rot=(qx, qy, qz, qw), pos=(px, py, pz)))
    return dict(joints=joints, index_map=idx)


def parse_g1m(d):
    ch = read_chunks(d)
    off, _ = ch["G1MG"]
    p = off + 12
    platform = d[p:p + 4].rstrip(b"\0").decode()
    bbox = struct.unpack_from("<6f", d, p + 8)
    nsec = struct.unpack_from("<I", d, p + 32)[0]
    p += 36
    model = dict(platform=platform, bbox=bbox, vbufs=[], layouts=[], ibufs=[], submeshes=[],
                 materials=[], lods=[], palettes=[])
    for _ in range(nsec):
        magic, ssize, count = struct.unpack_from("<III", d, p)
        q = p + 12
        if magic == 0x00010002:  # materials
            for _ in range(count):
                _, ntex, _, _ = struct.unpack_from("<4I", d, q); q += 16
                texs = []
                for _ in range(ntex):
                    tid, layer, ttype, _, wu, wv = struct.unpack_from("<6H", d, q); q += 12
                    texs.append(dict(index=tid, layer=layer, type=ttype, wrap=(wu, wv)))
                model["materials"].append(texs)
        elif magic == 0x00010004:  # vertex buffers
            for _ in range(count):
                _, stride, vcount, _ = struct.unpack_from("<4I", d, q); q += 16
                model["vbufs"].append(dict(stride=stride, count=vcount, data=d[q:q + stride * vcount]))
                q += stride * vcount
        elif magic == 0x00010005:  # attribute layouts
            for _ in range(count):
                nlist = struct.unpack_from("<I", d, q)[0]; q += 4
                bufs = struct.unpack_from(f"<{nlist}I", d, q); q += 4 * nlist
                nattr = struct.unpack_from("<I", d, q)[0]; q += 4
                attrs = []
                for _ in range(nattr):
                    buf, aoff, dtype, _, sem, layer = struct.unpack_from("<HHBBBB", d, q); q += 8
                    attrs.append(dict(buf=bufs[buf], offset=aoff, dtype=dtype, sem=sem, layer=layer))
                model["layouts"].append(attrs)
        elif magic == 0x00010006:  # joint palettes
            for _ in range(count):
                n = struct.unpack_from("<I", d, q)[0]; q += 4
                model["palettes"].append([struct.unpack_from("<3I", d, q + 12 * k) for k in range(n)])
                q += 12 * n
        elif magic == 0x00010007:  # index buffers
            for _ in range(count):
                icount, itype, _ = struct.unpack_from("<3I", d, q); q += 12
                dt = {8: "u1", 16: "<u2", 32: "<u4"}[itype]
                model["ibufs"].append(np.frombuffer(d, dt, icount, q).astype(np.int64))
                q += icount * (itype // 8)
                q = (q + 3) & ~3
        elif magic == 0x00010008:  # submeshes
            for k in range(count):
                v = struct.unpack_from("<14I", d, q + 56 * k)
                model["submeshes"].append(dict(flags=v[0], vbuf=v[1], palette=v[2], material=v[6],
                                               ibuf=v[7], prim=v[9], voff=v[10], vcount=v[11],
                                               ioff=v[12], icount=v[13]))
        elif magic == 0x00010009:  # LOD groups
            for _ in range(count):
                hdr = struct.unpack_from("<9I", d, q); q += 36
                meshes = []
                for _ in range(hdr[3] + hdr[4]):
                    name = d[q:q + 16].split(b"\0")[0].decode("ascii", "replace")
                    n = struct.unpack_from("<I", d, q + 24)[0]
                    meshes.append(dict(name=name, submeshes=list(struct.unpack_from(f"<{n}I", d, q + 28))))
                    q += 28 + 4 * n
                model["lods"].append(meshes)
        p += ssize
    if "G1MS" in ch:
        model["skeleton"] = parse_skeleton(d, ch["G1MS"][0])
    return model


def vertex_attributes(model, vbuf_index):
    """Return {semantic name: ndarray (count, comps)} for one vertex buffer."""
    vb = model["vbufs"][vbuf_index]
    rec = np.frombuffer(vb["data"], np.uint8).reshape(vb["count"], vb["stride"])
    out = {}
    for layout in model["layouts"]:
        for a in layout:
            if a["buf"] != vbuf_index or a["dtype"] not in DTYPES:
                continue
            dt, comps, norm = DTYPES[a["dtype"]]
            item = np.dtype(dt).itemsize * comps
            raw = np.ascontiguousarray(rec[:, a["offset"]:a["offset"] + item])
            arr = raw.view(dt).reshape(vb["count"], comps).astype(np.float64)
            if norm:
                arr /= norm
            name = SEMANTICS.get(a["sem"], f"sem{a['sem']}")
            if a["layer"]:
                name += str(a["layer"])
            out.setdefault(name, arr)
    return out


def triangles(model, sm):
    """Return (n, 3) vertex indices for a submesh, unrolling strips with correct winding."""
    idx = model["ibufs"][sm["ibuf"]][sm["ioff"]:sm["ioff"] + sm["icount"]]
    if sm["prim"] == 3:
        return idx.reshape(-1, 3)
    tris = []
    for i in range(len(idx) - 2):
        a, b, c = idx[i], idx[i + 1], idx[i + 2]
        if a == b or b == c or a == c:
            continue
        tris.append((a, b, c) if i % 2 == 0 else (b, a, c))
    return np.array(tris, np.int64).reshape(-1, 3)
