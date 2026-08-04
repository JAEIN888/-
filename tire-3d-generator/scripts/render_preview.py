#!/usr/bin/env python3
"""Dependency-free preview renderer for the generated tire.

No GPU, no OpenGL — a small vectorized numpy z-buffer rasterizer with flat
Lambert shading. Enough to verify the tread pattern is actually carved into the
crown and that the sidewall lettering reads. Renders a few labelled views into a
single PNG.

Usage:
  python render_preview.py MODEL.stl --out preview.png
"""
import argparse
import numpy as np
import trimesh


def look_at(eye, target, up=(0, 0, 1)):
    eye = np.asarray(eye, float); target = np.asarray(target, float)
    f = target - eye; f /= np.linalg.norm(f)
    up = np.asarray(up, float)
    s = np.cross(f, up)
    if np.linalg.norm(s) < 1e-9:
        up = np.array([0, 1.0, 0]); s = np.cross(f, up)
    s /= np.linalg.norm(s)
    u = np.cross(s, f)
    R = np.stack([s, u, -f])          # world -> camera rotation
    return R, eye


def rasterize(V, F, R, eye, W, H, light_dir, fov_deg=32.0, bg=(18, 18, 22)):
    """Orthographic-ish perspective z-buffer. Returns HxWx3 uint8."""
    # to camera space
    C = (V - eye) @ R.T
    z = -C[:, 2]                       # depth in front of camera (positive)
    f = 1.0 / np.tan(np.radians(fov_deg) / 2.0)
    eps = 1e-6
    xs = C[:, 0] / np.maximum(z, eps) * f
    ys = C[:, 1] / np.maximum(z, eps) * f
    px = (xs * 0.5 + 0.5) * (W - 1)
    py = (1.0 - (ys * 0.5 + 0.5)) * (H - 1)
    P = np.stack([px, py], 1)

    # per-face shading (flat) from world-space normals
    v0, v1, v2 = V[F[:, 0]], V[F[:, 1]], V[F[:, 2]]
    n = np.cross(v1 - v0, v2 - v0)
    ln = np.linalg.norm(n, axis=1, keepdims=True)
    n = n / np.maximum(ln, 1e-9)
    # face centre toward camera for backface cull
    fc = (v0 + v1 + v2) / 3.0
    view = eye - fc; view /= np.maximum(np.linalg.norm(view, axis=1, keepdims=True), 1e-9)
    facing = np.einsum('ij,ij->i', n, view)
    front = facing > 0.0
    L = np.asarray(light_dir, float); L /= np.linalg.norm(L)
    lam = np.clip(np.einsum('ij,j->i', n, L), 0, 1)
    shade = 0.22 + 0.78 * lam          # ambient + diffuse

    img = np.zeros((H, W, 3), np.float32)
    img[:] = np.asarray(bg, float) / 255.0
    zbuf = np.full((H, W), np.inf, np.float32)

    fp = P[F]                          # (nF,3,2)
    fz = z[F].mean(1)
    base = np.array([0.80, 0.82, 0.86])

    order = np.where(front)[0]
    # far-to-near helps a bit but z-buffer is authoritative
    order = order[np.argsort(-fz[order])]
    for fi in order:
        a, b, c = fp[fi]
        minx = int(max(np.floor(min(a[0], b[0], c[0])), 0))
        maxx = int(min(np.ceil(max(a[0], b[0], c[0])), W - 1))
        miny = int(max(np.floor(min(a[1], b[1], c[1])), 0))
        maxy = int(min(np.ceil(max(a[1], b[1], c[1])), H - 1))
        if minx > maxx or miny > maxy:
            continue
        xs_ = np.arange(minx, maxx + 1)
        ys_ = np.arange(miny, maxy + 1)
        gx, gy = np.meshgrid(xs_, ys_)
        d = ((b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1]))
        if abs(d) < 1e-9:
            continue
        w0 = ((b[1] - c[1]) * (gx - c[0]) + (c[0] - b[0]) * (gy - c[1])) / d
        w1 = ((c[1] - a[1]) * (gx - c[0]) + (a[0] - c[0]) * (gy - c[1])) / d
        w2 = 1 - w0 - w1
        inside = (w0 >= 0) & (w1 >= 0) & (w2 >= 0)
        if not inside.any():
            continue
        zz = fz[fi]
        yy = gy[inside]; xx = gx[inside]
        cur = zbuf[yy, xx]
        closer = zz < cur
        if not closer.any():
            continue
        yy = yy[closer]; xx = xx[closer]
        zbuf[yy, xx] = zz
        img[yy, xx] = base * shade[fi]
    return (np.clip(img, 0, 1) * 255).astype(np.uint8)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("stl")
    ap.add_argument("--out", default="preview.png")
    ap.add_argument("--res", type=int, default=560)
    a = ap.parse_args()

    m = trimesh.load(a.stl)
    V = m.vertices.copy()
    V -= V.mean(0)
    F = m.faces
    rad = np.linalg.norm(V, axis=1).max()
    print(f"loaded {len(F)} faces, radius {rad:.1f}")

    from PIL import Image, ImageDraw, ImageFont
    dist = rad * 3.1
    views = [
        ("3/4 view",        (dist*0.75, -dist*0.72, dist*0.62)),
        ("tread / crown",   (dist*0.02, -dist*0.02, dist*1.05)),
        ("sidewall (ROADONE)", (0.02*dist, 0.02*dist, -dist*1.05)),
    ]
    light = (0.5, -0.7, 0.75)
    tiles = []
    W = H = a.res
    for name, eye in views:
        R, e = look_at(eye, (0, 0, 0))
        img = rasterize(V, F, R, np.asarray(e, float), W, H, light)
        tile = Image.fromarray(img)
        d = ImageDraw.Draw(tile)
        try:
            fnt = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 20)
        except Exception:
            fnt = ImageFont.load_default()
        d.rectangle([0, 0, W, 28], fill=(0, 0, 0))
        d.text((8, 4), name, fill=(240, 240, 240), font=fnt)
        tiles.append(tile)
        print(f"  rendered: {name}")

    gap = 8
    total = Image.new("RGB", (W * len(tiles) + gap * (len(tiles) - 1), H), (30, 30, 34))
    for i, t in enumerate(tiles):
        total.paste(t, (i * (W + gap), 0))
    total.save(a.out)
    print("saved", a.out)


if __name__ == "__main__":
    main()
