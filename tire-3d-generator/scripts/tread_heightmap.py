"""Height-map tread engine — the fix for the fidelity gap in STATUS.md.

Instead of cutting parametric boxes out of a revolved solid, this engraves a real
tread photo/render into the crown by radial displacement of a dense revolve.
The result stays a single watertight solid (torus topology, Euler number 0), so
it drops straight into the same STL / mould / viewer pipeline.

    from tread_heightmap import load_pattern, heightmap_tire
    pat  = load_pattern("hd55")
    tire = heightmap_tire(parse_size("315/60R22.5"), pat, seg=47*32)
"""
import json, os
import numpy as np
import cv2
import trimesh

HERE = os.path.dirname(os.path.abspath(__file__))
PATTERN_DIR = os.path.join(HERE, "..", "patterns")


# --------------------------------------------------------------------- #
#  pattern library
# --------------------------------------------------------------------- #
class Pattern:
    def __init__(self, name, meta, tile_path):
        from PIL import Image
        self.name, self.meta, self.tile_path = name, meta, tile_path
        a = np.asarray(Image.open(tile_path)).astype(np.float64)
        self.h = a / (65535.0 if a.max() > 255 else 255.0)
        self.H, self.W = self.h.shape

    pitches              = property(lambda s: int(s.meta["pitches"]))
    tread_width_over_od  = property(lambda s: float(s.meta["tread_width_over_od"]))
    groove_depth_mm      = property(lambda s: float(s.meta.get("groove_depth_mm", 16.0)))
    display_name         = property(lambda s: s.meta.get("display_name", s.name.upper()))

    def sample(self, v, t, field=None):
        h = self.h if field is None else field
        u = (np.clip(t, -1, 1) * 0.5 + 0.5) * (self.W - 1)
        v = np.mod(v, self.H)
        i0 = np.floor(v).astype(np.int64); i1 = (i0 + 1) % self.H; fi = v - i0
        j0 = np.clip(np.floor(u).astype(np.int64), 0, self.W - 1)
        j1 = np.clip(j0 + 1, 0, self.W - 1); fj = u - j0
        return ((h[i0[:, None], j0[None, :]] * (1 - fi)[:, None] +
                 h[i1[:, None], j0[None, :]] * fi[:, None]) * (1 - fj)[None, :] +
                (h[i0[:, None], j1[None, :]] * (1 - fi)[:, None] +
                 h[i1[:, None], j1[None, :]] * fi[:, None]) * fj[None, :])

    def __repr__(self):
        return "<Pattern %s  %d pitches  TW/OD %.4f  depth %.1fmm>" % (
            self.name, self.pitches, self.tread_width_over_od, self.groove_depth_mm)


def list_patterns():
    if not os.path.isdir(PATTERN_DIR):
        return []
    return sorted(d for d in os.listdir(PATTERN_DIR)
                  if os.path.isfile(os.path.join(PATTERN_DIR, d, "pattern.json")))


def load_pattern(name):
    d = os.path.join(PATTERN_DIR, name)
    mp = os.path.join(d, "pattern.json")
    if not os.path.isfile(mp):
        raise KeyError("등록되지 않은 패턴 %r — 사용 가능: %s"
                       % (name, ", ".join(list_patterns()) or "(없음)"))
    meta = json.load(open(mp, encoding="utf-8"))
    return Pattern(name, meta, os.path.join(d, meta["tile"]))


# --------------------------------------------------------------------- #
#  casting adjustment  (silicone needs a minimum slit width AT MODEL SCALE)
# --------------------------------------------------------------------- #
def for_casting(pattern, scale=1.0, min_slit_model_mm=0.45, aspect=3.5,
                od_mm=None, draft_deg=9.0):
    """Return a height array re-cut for silicone casting at the given scale.

    A 0.55 mm sipe scaled to 1:5 is 0.11 mm — silicone cannot fill or release it.
    Slits are widened so they measure `min_slit_model_mm` on the finished model,
    and shallowed to `aspect`:1 so they demould.
    """
    import cv2
    h = pattern.h
    P, W = h.shape
    od = od_mm or 1000.0
    tw_mm = pattern.tread_width_over_od * od
    pxmm = W / tw_mm
    depth = pattern.groove_depth_mm

    main = (h < 0.62).astype(np.uint8)
    main = cv2.morphologyEx(main, cv2.MORPH_OPEN,
                            cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))
    slit_full = min_slit_model_mm / max(scale, 1e-6)
    k = max(1, int(round(slit_full * pxmm / 2)) * 2 + 1)
    thin = ((h < 0.72) & (main == 0)).astype(np.uint8)
    thin = cv2.dilate(thin, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    run = depth * np.tan(np.radians(draft_deg)) * pxmm
    out = np.where(main > 0,
                   np.clip(1.0 - cv2.distanceTransform(main, cv2.DIST_L2, 5) / max(run, 1), 0, 1),
                   1.0)
    sd = min(depth * 0.55, slit_full * aspect) / depth
    out = np.where((thin > 0) & (main == 0), 1.0 - sd, out)
    out = cv2.GaussianBlur(out.astype(np.float32), (0, 0), 1.0)
    return np.clip(out, 0, 1)


# --------------------------------------------------------------------- #
#  crown profile + displacement
# --------------------------------------------------------------------- #
def _profile(Ro, HW, rb, tread_w, n_tread, n_should, n_side,
             crown_drop=None, shoulder_r=None, bead_inset=0.0):
    ht = tread_w / 2.0
    crown_drop = crown_drop if crown_drop else 0.0180 * ht
    shoulder_r = shoulder_r if shoulder_r else 0.100 * ht
    Rc = (ht ** 2 + crown_drop ** 2) / (2 * crown_drop)
    xt = np.linspace(-ht, ht, n_tread)
    rt = Ro - Rc + np.sqrt(np.maximum(Rc ** 2 - xt ** 2, 0.0))
    a0 = np.arctan(-ht / np.sqrt(max(Rc ** 2 - ht ** 2, 1e-9)))
    a1 = -np.radians(58.0)
    t = np.linspace(0.0, 1.0, n_should)[1:]
    cx = ht + shoulder_r * np.sin(a0); cr = rt[-1] - shoulder_r * np.cos(a0)
    aa = a0 + (a1 - a0) * t
    xs = cx - shoulder_r * np.sin(aa); rs = cr + shoulder_r * np.cos(aa)
    u = np.linspace(0.0, 1.0, n_side)[1:]
    p0 = np.array([xs[-1], rs[-1]])
    p1 = np.array([HW * 1.10, rb + 0.42 * (rs[-1] - rb)])
    p2 = np.array([HW * 0.62, rb - bead_inset])   # sit inside the rim barrel:
                                                  # coincident faces break booleans
    b = ((1 - u)[:, None] ** 2 * p0 + 2 * (1 - u)[:, None] * u[:, None] * p1
         + u[:, None] ** 2 * p2)
    x = np.concatenate([-b[::-1, 0], -xs[::-1], xt, xs, b[:, 0]])
    r = np.concatenate([b[::-1, 1], rs[::-1], rt, rs, b[:, 1]])
    kind = np.concatenate([np.zeros(len(b)), np.ones(len(xs)),
                           np.full(len(xt), 2.0), np.ones(len(xs)), np.zeros(len(b))])
    return x, r, kind


def heightmap_tire(d, pattern, seg=None, depth_mm=None, tread_w=None,
                   n_tread=440, n_should=44, n_side=70, taper_mm=None,
                   height=None, sidewall_relief=None, sw_mm_per_px=None,
                   sw_emboss_mm=1.0, as_trimesh=True, bead_inset=None,
                   polish=0.0):
    """d: dict from generate_tire.parse_size().  Returns a watertight trimesh.

    polish>0 lightly 'sands' the tread: an anisotropic Gaussian on the height
    field, stronger circumferentially (kills the stair-steps left by sampling
    the tall tile at seg points/rev) and gentle laterally (keeps sipe/groove
    walls crisp). polish is the circumferential sigma in tile rows.
    """
    Ro, rb, HW = d["Ro"], d["rb"], d["HW"]
    tw = tread_w or pattern.tread_width_over_od * d["outer_d"]
    N = pattern.pitches
    depth = pattern.groove_depth_mm if depth_mm is None else depth_mm
    seg = seg or N * 96
    taper_mm = taper_mm or 0.10 * tw
    hfield = pattern.h if height is None else height
    if polish and polish > 0:
        sy = float(polish)                 # circumferential (rows) — anti-alias
        sx = max(0.5, 0.3 * float(polish)) # lateral — keep sipe walls crisp
        pad = int(np.ceil(sy * 3)) + 1
        hp = np.vstack([hfield[-pad:], hfield, hfield[:pad]])   # wrap in v (cyclic)
        hp = cv2.GaussianBlur(hp.astype(np.float32), (0, 0),
                              sigmaX=sx, sigmaY=sy, borderType=cv2.BORDER_REPLICATE)
        hfield = np.clip(hp[pad:-pad], 0.0, 1.0)
    bead_inset = rb * 0.006 if bead_inset is None else bead_inset

    x, r, kind = _profile(Ro, HW, rb, tw, n_tread, n_should, n_side,
                          bead_inset=bead_inset)
    M = len(x)
    over = np.clip((np.abs(x) - tw / 2.0) / taper_mm, 0.0, 1.0)
    amp = depth * np.where(kind >= 1, 0.5 * (1 + np.cos(np.pi * over)), 0.0)
    amp[kind == 0] = 0.0
    t = np.clip(x / (tw / 2.0), -1.0, 1.0)

    th = np.arange(seg) * (2 * np.pi / seg)
    v = th / (2 * np.pi) * N * pattern.H
    h = pattern.sample(v, t, field=hfield)
    rr = r[None, :] - amp[None, :] * (1.0 - h)
    xx = np.repeat(x[None, :], seg, 0)
    ct, st = np.cos(th)[:, None], np.sin(th)[:, None]

    if sidewall_relief is not None:
        S = sidewall_relief.shape[0]; ctr = S / 2.0
        dxp, drp = np.gradient(x), np.gradient(r)
        ln = np.hypot(dxp, drp)
        nxp, nrp = drp / ln, -dxp / ln
        sgn = np.sign(np.where(x == 0, 1.0, x))
        nxp, nrp = nxp * sgn, nrp * sgn
        side = (kind == 0).astype(np.float32)
        jj = np.clip((ctr + sgn[None, :] * (rr * ct) / sw_mm_per_px).astype(np.int64), 0, S - 1)
        ii = np.clip((ctr - (rr * st) / sw_mm_per_px).astype(np.int64), 0, S - 1)
        e = sidewall_relief[ii, jj] * sw_emboss_mm * side[None, :]
        rr = rr + e * nrp[None, :]
        xx = xx + e * nxp[None, :]

    # tyre axis = z  (matches generate_tire.py's convention)
    V = np.empty((seg * M, 3), np.float64)
    V[:, 0] = (rr * ct).ravel()
    V[:, 1] = (rr * st).ravel()
    V[:, 2] = xx.ravel()

    # One uniform grid, cyclic in BOTH directions (theta and the profile).
    # Rolling the profile index closes the bead-to-bead cavity as part of the
    # same grid, so winding is consistent by construction - no per-face tests.
    idx = np.arange(seg * M).reshape(seg, M)
    a = idx
    b = np.roll(idx, -1, axis=1)
    c = np.roll(idx, -1, axis=0)
    e = np.roll(np.roll(idx, -1, axis=0), -1, axis=1)
    F = np.concatenate([np.stack([a, c, b], -1).reshape(-1, 3),
                        np.stack([b, c, e], -1).reshape(-1, 3)]).astype(np.int64)

    if not as_trimesh:
        return V, F
    m = trimesh.Trimesh(vertices=V, faces=F, process=False)
    if m.volume < 0:                       # single global orientation test
        m.invert()
    return m
