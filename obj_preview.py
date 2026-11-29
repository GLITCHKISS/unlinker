#!/usr/bin/env python3
"""Render textured previews of exported OBJ files (side, 3/4 and back views).

Reads the OBJ, its MTL and the diffuse PNG back in, so it checks the export
itself. Requires numpy and Pillow.
"""
import argparse
import os

import numpy as np
from PIL import Image, ImageDraw


def load_obj(path):
    v, vt, vn, faces, tex = [], [], [], [], None
    base = os.path.dirname(path)
    for line in open(path):
        p = line.split()
        if not p:
            continue
        if p[0] == "v":
            v.append([float(x) for x in p[1:4]])
        elif p[0] == "vt":
            vt.append([float(x) for x in p[1:3]])
        elif p[0] == "vn":
            vn.append([float(x) for x in p[1:4]])
        elif p[0] == "f":
            faces.append([[int(k) - 1 for k in c.split("/")] for c in p[1:4]])
        elif p[0] == "mtllib":
            for ml in open(os.path.join(base, p[1])):
                q = ml.split()
                if q and q[0] == "map_Kd" and tex is None:
                    tex = np.asarray(Image.open(os.path.join(base, q[1])).convert("RGB")).astype(np.float64)
    return np.array(v), np.array(vt), np.array(vn), np.array(faces), tex


def rotation(yaw, pitch):
    cy, sy, cp, sp = np.cos(yaw), np.sin(yaw), np.cos(pitch), np.sin(pitch)
    ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    rx = np.array([[1, 0, 0], [0, cp, -sp], [0, sp, cp]])
    return rx @ ry


def render(obj, size, R):
    """Z-buffered, per-pixel textured orthographic render. Needs UVs and normals."""
    v, vt, vn, f, tex = obj
    ext = v.max(0) - v.min(0)
    order = np.argsort(ext)[::-1]          # longest axis horizontal, next one vertical
    base = np.zeros((3, 3))
    for row, axis in enumerate(order):
        base[row, axis] = 1
    M = R @ base
    P = (v - (v.max(0) + v.min(0)) / 2) @ M.T
    N = vn @ M.T
    s = (size * 0.86) / max(np.ptp(P[:, 0]), np.ptp(P[:, 1]))
    sx = P[:, 0] * s + size / 2
    sy = size / 2 - P[:, 1] * s
    zb = np.full((size, size), -np.inf)
    img = np.zeros((size, size, 3))
    img[:] = (38, 40, 48)
    light = np.array([0.35, 0.55, 0.76])
    light /= np.linalg.norm(light)
    if tex is None:
        tex = np.full((1, 1, 3), 200.0)
    th, tw = tex.shape[:2]
    for face in f:
        vi = [c[0] for c in face]
        ti = [c[1] for c in face]
        ni = [c[2] for c in face]
        x, y, z = sx[vi], sy[vi], P[vi, 2]
        x0, x1 = int(max(0, np.floor(x.min()))), int(min(size - 1, np.ceil(x.max())))
        y0, y1 = int(max(0, np.floor(y.min()))), int(min(size - 1, np.ceil(y.max())))
        if x1 < x0 or y1 < y0:
            continue
        gx, gy = np.meshgrid(np.arange(x0, x1 + 1) + 0.5, np.arange(y0, y1 + 1) + 0.5)
        d = (y[1] - y[2]) * (x[0] - x[2]) + (x[2] - x[1]) * (y[0] - y[2])
        if abs(d) < 1e-9:
            continue
        w0 = ((y[1] - y[2]) * (gx - x[2]) + (x[2] - x[1]) * (gy - y[2])) / d
        w1 = ((y[2] - y[0]) * (gx - x[2]) + (x[0] - x[2]) * (gy - y[2])) / d
        w2 = 1 - w0 - w1
        zz = w0 * z[0] + w1 * z[1] + w2 * z[2]
        sub = zb[y0:y1 + 1, x0:x1 + 1]
        draw = (w0 >= 0) & (w1 >= 0) & (w2 >= 0) & (zz > sub)
        if not draw.any():
            continue
        uvs = vt[ti]
        u = w0 * uvs[0, 0] + w1 * uvs[1, 0] + w2 * uvs[2, 0]
        vv = w0 * uvs[0, 1] + w1 * uvs[1, 1] + w2 * uvs[2, 1]
        px = np.clip(((u % 1) * tw).astype(int), 0, tw - 1)
        py = np.clip(((1 - (vv % 1)) * th).astype(int), 0, th - 1)
        nn = w0[..., None] * N[ni[0]] + w1[..., None] * N[ni[1]] + w2[..., None] * N[ni[2]]
        nn /= np.linalg.norm(nn, axis=-1, keepdims=True) + 1e-9
        shade = 0.35 + 0.65 * np.abs(nn @ light)
        region = img[y0:y1 + 1, x0:x1 + 1]
        region[draw] = (tex[py, px] * shade[..., None])[draw]
        sub[draw] = zz[draw]
    return Image.fromarray(np.clip(img, 0, 255).astype(np.uint8))


def main():
    ap = argparse.ArgumentParser(description="Render textured previews of OBJ files exported by g1m_export.py.")
    ap.add_argument("output", help="PNG to write")
    ap.add_argument("objs", nargs="+", help="OBJ files to render, one row each")
    ap.add_argument("--size", type=int, default=360, help="pixel size of each view (default 360)")
    args = ap.parse_args()
    size = args.size
    views = [rotation(0, 0), rotation(np.radians(35), np.radians(-20)), rotation(np.radians(180), 0)]
    sheet = Image.new("RGB", (size * len(views) + 128, (size + 18) * len(args.objs)), (20, 20, 26))
    dr = ImageDraw.Draw(sheet)
    for r, path in enumerate(args.objs):
        obj = load_obj(path)
        y = r * (size + 18)
        dr.text((6, y + 3), os.path.basename(path), fill=(255, 240, 150))
        for k, R in enumerate(views):
            sheet.paste(render(obj, size, R), (k * size, y + 18))
        if obj[4] is not None:
            sheet.paste(Image.fromarray(obj[4].astype(np.uint8)).resize((128, 128), Image.NEAREST),
                        (size * len(views), y + 18))
    sheet.save(args.output)
    print(args.output)


if __name__ == "__main__":
    main()
