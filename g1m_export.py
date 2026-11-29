#!/usr/bin/env python3
"""Export a Hyrule Warriors Legends (3DS) model entry (G1M + G1T) to OBJ/MTL/PNG.

A model entry is a folder written by unlinker.py that holds 0000.g1m and its
.g1t textures. Exports the first LOD, one OBJ object per submesh, normals and
UVs, with every texture saved as PNG and diffuse maps wired up in the MTL.
Static geometry only (no skeleton or skinning). Requires numpy and Pillow.
"""
import argparse
import glob
import os

from g1m_parse import parse_g1m, vertex_attributes, triangles
from g1t_decode import parse_g1t, decode_texture


def export(entry_dir, out_dir, name):
    os.makedirs(out_dir, exist_ok=True)
    model = parse_g1m(open(os.path.join(entry_dir, "0000.g1m"), "rb").read())

    tex_files = []
    for g1t in sorted(glob.glob(os.path.join(entry_dir, "*.g1t"))):
        data = open(g1t, "rb").read()
        for tex in parse_g1t(data):
            fn = f"{name}_tex{len(tex_files)}.png"
            decode_texture(data, tex).save(os.path.join(out_dir, fn))
            tex_files.append(fn)

    lod0 = None
    if model["lods"] and model["lods"][0]:
        lod0 = {s for mesh in model["lods"][0] for s in mesh["submeshes"]}

    obj = [f"# {name}: exported from {os.path.basename(os.path.normpath(entry_dir))} (G1M {model['platform']})",
           f"mtllib {name}.mtl"]
    used_mats, vbase, tri_count = set(), 1, 0
    for si, sm in enumerate(model["submeshes"]):
        if lod0 is not None and si not in lod0:
            continue
        va = vertex_attributes(model, sm["vbuf"])
        pos, nrm, uv = va["position"], va.get("normal"), va.get("uv")
        tris = triangles(model, sm)
        used = sorted(set(tris.ravel().tolist()))
        remap = {old: new for new, old in enumerate(used)}
        used_mats.add(sm["material"])
        obj.append(f"o {name}_part{si}")
        obj.append(f"usemtl mat{sm['material']}")
        obj += ["v {:.6f} {:.6f} {:.6f}".format(*pos[i]) for i in used]
        if uv is not None:
            # PNGs are stored top row first; G1M UVs have v=0 at the top
            obj += ["vt {:.6f} {:.6f}".format(uv[i][0], 1.0 - uv[i][1]) for i in used]
        if nrm is not None:
            obj += ["vn {:.6f} {:.6f} {:.6f}".format(*nrm[i]) for i in used]
        if uv is not None and nrm is not None:
            fmt = "{0}/{0}/{0}"
        elif uv is not None:
            fmt = "{0}/{0}"
        elif nrm is not None:
            fmt = "{0}//{0}"
        else:
            fmt = "{0}"
        for tri in tris:
            obj.append("f " + " ".join(fmt.format(remap[k] + vbase) for k in tri))
        vbase += len(used)
        tri_count += len(tris)

    mtl = []
    for mi in sorted(used_mats):
        texs = model["materials"][mi] if mi < len(model["materials"]) else []
        diffuse = next((t["index"] for t in texs if t["type"] == 1), texs[0]["index"] if texs else None)
        mtl += [f"newmtl mat{mi}", "Ka 1 1 1", "Kd 1 1 1", "Ks 0 0 0", "d 1", "illum 1"]
        if diffuse is not None and diffuse < len(tex_files):
            mtl.append(f"map_Kd {tex_files[diffuse]}")
        mtl.append("")

    with open(os.path.join(out_dir, f"{name}.obj"), "w", newline="\n") as fh:
        fh.write("\n".join(obj) + "\n")
    with open(os.path.join(out_dir, f"{name}.mtl"), "w", newline="\n") as fh:
        fh.write("\n".join(mtl))
    return dict(vertices=vbase - 1, triangles=tri_count, textures=tex_files)


def main():
    ap = argparse.ArgumentParser(description="Export a Hyrule Warriors Legends (3DS) model entry to OBJ/MTL/PNG.")
    ap.add_argument("entry", help="model entry folder from unlinker.py (contains 0000.g1m and a .g1t)")
    ap.add_argument("output", help="folder to write the OBJ, MTL and PNGs into")
    ap.add_argument("name", help="base name for the exported files")
    args = ap.parse_args()
    info = export(args.entry, args.output, args.name)
    print(f"{args.name}: {info['vertices']} vertices, {info['triangles']} triangles, textures {info['textures']}")


if __name__ == "__main__":
    main()
