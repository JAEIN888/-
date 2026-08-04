"""Sidewall relief map: embossed markings + decorative bands, in polar layout.

Produces a square float32 image covering the disc  |y|,|z| <= R_out (mm).
Value 0 = flush with the smooth sidewall, 1 = full emboss height.
"""
import os
import numpy as np
from PIL import Image, ImageDraw, ImageFont

def _first_font(*candidates):
    """Return the first font path that actually exists, else a matplotlib-bundled
    DejaVu bold as a last resort. Keeps the pipeline working on machines that lack
    the condensed variant (or the system dejavu package) without any env setup."""
    for c in candidates:
        if c and os.path.isfile(c):
            return c
    try:
        import matplotlib, glob
        ttf = os.path.join(os.path.dirname(matplotlib.__file__),
                           "mpl-data", "fonts", "ttf")
        hit = glob.glob(os.path.join(ttf, "DejaVuSans-Bold.ttf")) or \
              glob.glob(os.path.join(ttf, "DejaVuSans*.ttf"))
        if hit:
            return hit[0]
    except Exception:
        pass
    # let PIL raise a clear error if nothing at all is available
    return candidates[0] if candidates else "DejaVuSans-Bold.ttf"


_SYS = "/usr/share/fonts/truetype/dejavu"
FONT_BOLD = _first_font(os.environ.get("TIRE3D_FONT_BOLD"),
                        os.path.join(_SYS, "DejaVuSans-Bold.ttf"))
# condensed is optional; fall back to the regular bold when it is missing
FONT_COND = _first_font(os.environ.get("TIRE3D_FONT_COND"),
                        os.path.join(_SYS, "DejaVuSansCondensed-Bold.ttf"),
                        FONT_BOLD)


def _text_img(txt, px, font_path, tracking=0.0):
    f = ImageFont.truetype(font_path, px)
    w = sum(int(f.getlength(c) + tracking * px) for c in txt) + px
    im = Image.new("L", (w, int(px * 1.9)), 0)
    d = ImageDraw.Draw(im)
    x = px * 0.5
    for c in txt:
        d.text((x, px * 0.35), c, fill=255, font=f)
        x += f.getlength(c) + tracking * px
    return im.crop(im.getbbox() or (0, 0, 1, 1))


def arc_text(canvas, txt, r_mm, size_mm, mm_per_px, cx, cy,
             start_deg=90.0, direction=-1, font=FONT_COND, tracking=0.10,
             face_out=True):
    """Lay `txt` along a circle of radius r_mm, character by character."""
    px = max(int(size_mm / mm_per_px), 6)
    f = ImageFont.truetype(font, px)
    widths = [f.getlength(c) + tracking * px for c in txt]
    total = sum(widths)
    ang = np.degrees(total / (r_mm / mm_per_px))          # arc subtended, deg
    a = start_deg - direction * ang / 2.0
    for c, w in zip(txt, widths):
        a += direction * np.degrees(w / 2.0 / (r_mm / mm_per_px))
        gl = _text_img(c, px, font)
        if gl.size[0] < 1:
            a += direction * np.degrees(w / 2.0 / (r_mm / mm_per_px))
            continue
        rot = a - 90.0 if face_out else a + 90.0
        g = gl.rotate(rot, expand=True, resample=Image.BICUBIC)
        rad = np.radians(a)
        px_r = r_mm / mm_per_px
        X = cx + px_r * np.cos(rad) - g.size[0] / 2
        Y = cy - px_r * np.sin(rad) - g.size[1] / 2
        canvas.paste(g, (int(round(X)), int(round(Y))), g)
        a += direction * np.degrees(w / 2.0 / (r_mm / mm_per_px))


def build(R_out=538.0, size_px=3072, brand="ROADONE", pattern="GD58",
          tyre_size="315/80R22.5",
          line_top="ALL STEEL RADIAL  REGROOVABLE  TUBELESS  M+S",
          line_bot="MAX LOAD SINGLE 3550kg (7830lbs) AT 900kPa (130psi) COLD",
          origin="MADE IN CHINA", r_min=None, r_max=None):
    mm_per_px = 2.0 * R_out / size_px
    cx = cy = size_px / 2.0
    canvas = Image.new("L", (size_px, size_px), 0)
    d = ImageDraw.Draw(canvas)

    # --- decorative circumferential bands (fine radial knurling) -------------
    yy, xx = np.mgrid[0:size_px, 0:size_px].astype(np.float32)
    r = np.hypot(xx - cx, yy - cy) * mm_per_px
    th = np.arctan2(-(yy - cy), xx - cx)
    knurl = np.zeros((size_px, size_px), np.float32)
    for f0, f1, n in ((0.740, 0.781, 360), (0.558, 0.580, 300)):
        r0, r1 = f0*R_out, f1*R_out
        band = (r > r0) & (r < r1)
        k = 0.5 + 0.5 * np.cos(th * n)
        edge = np.clip(np.minimum(r - r0, r1 - r) / 3.0, 0, 1)
        knurl = np.maximum(knurl, band * k * edge)

    # --- text ---------------------------------------------------------------
    arc_text(canvas, line_top, 0.840*R_out, 0.0372*R_out, mm_per_px, cx, cy, 90, -1)
    arc_text(canvas, origin,   0.788*R_out, 0.0205*R_out, mm_per_px, cx, cy, 90, -1)
    arc_text(canvas, brand,    0.691*R_out, 0.1152*R_out, mm_per_px, cx, cy, 90, -1,
             font=FONT_BOLD, tracking=0.06)
    arc_text(canvas, tyre_size, 0.680*R_out, 0.0744*R_out, mm_per_px, cx, cy, 270, -1,
             font=FONT_BOLD, tracking=0.05)
    arc_text(canvas, pattern,  0.684*R_out, 0.0855*R_out, mm_per_px, cx, cy, 0, -1,
             font=FONT_BOLD, tracking=0.05)
    arc_text(canvas, line_bot, 0.617*R_out, 0.0260*R_out, mm_per_px, cx, cy, 180, -1)

    txt = np.asarray(canvas).astype(np.float32) / 255.0
    h = np.maximum(txt, 0.55 * knurl)

    # keep everything inside the sidewall annulus
    # keep the relief clear of the rim flange: embossed geometry that reaches the
    # wheel makes the tyre-wheel boolean non-manifold
    rmin = 0.543 * R_out if r_min is None else r_min
    rmax = 0.874 * R_out if r_max is None else r_max
    h *= ((r > rmin) & (r < rmax)).astype(np.float32)
    return h, mm_per_px


def demo():
    return build()
