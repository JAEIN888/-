---
name: tire-3d-generator
description: >
  Generate clean, watertight, 3D-printable / silicone-mold-ready tire + wheel models from a
  tire size spec (e.g. 315/60R22.5). Produces STL + OBJ + an interactive in-browser 3D preview,
  with optional embossed sidewall lettering (brand, model, size) and selectable tread patterns
  and wheel styles. Use this skill WHENEVER the user wants a 3D tire, a tire miniature, a tire/wheel
  model for 3D printing or mold-making, a promotional tire replica, or mentions a tire size code
  like "315/60R22.5", "11R22.5", "225/45R17" together with any 3D / print / mold / miniature intent —
  even if they don't say "generate a model" explicitly. Prefer this over photogrammetry or
  image-to-3D for tires: it is reliable, needs no GPU, and always outputs a printable single solid.
---

# Tire 3D Generator

Turn a tire specification into a **print/mold-ready 3D model**. A tire + steel/spoke wheel is a
surface of revolution, so a closed cross-section profile is revolved and booleaned (tread grooves,
wheel holes, sidewall lettering) into a guaranteed **watertight, manifold, single-body solid** —
exactly what a slicer or a silicone-mold master needs. No GPU, no scanning, no cleanup roulette.

## When to use this

Reach for this skill for anything tire-shaped and 3D: "make a 3D model of a 315/60R22.5 tire",
"I need a printable tire miniature for a promo giveaway", "turn our HD55 into an STL for molding",
"tire keychain model", "3D tire for our product page". If the user uploaded a broken/render-only
tire mesh and wants it printable, generating a fresh parametric solid here is usually far more
reliable than repairing the shell — offer that.

## Dependencies

```bash
pip install trimesh manifold3d numpy scipy shapely matplotlib networkx
```

These are standard and install quickly. `manifold3d` is what guarantees clean boolean results.

## Workflow

### 1. Collect the spec (ask only for what's missing)

Gather from the user, using sensible defaults when they don't care:

| Parameter | Flag | Default | Notes |
|---|---|---|---|
| Tire size | `--size` | required | e.g. `315/60R22.5`. Parsed to real mm dimensions. |
| Brand text | `--brand` | none | Embossed on sidewall, e.g. `ROADONE`. |
| Model text | `--model` | none | Embossed at the bottom, e.g. `HD55`. |
| Tread pattern | `--tread` | `drive` | `drive` / `highway` / `block` / `smooth`. |
| Wheel style | `--wheel` | `steel` | `steel` (disc, 10 bolt + 5 vent holes) or `spoke`. |
| Output scale | `--scale` | `1.0` | Real size is in mm; miniature e.g. `0.08`. |
| No lettering | `--no-sidewall-text` | off | Skip sidewall emboss. |

Only the size is strictly required. If the user gives a brand/model, emboss it; otherwise skip.

### 2. Generate the model

```bash
python scripts/generate_tire.py --size 315/60R22.5 --brand ROADONE --model HD55 \
    --tread drive --wheel steel --out ROADONE_HD55.stl
```

This writes `ROADONE_HD55.stl`, `ROADONE_HD55.obj`, and `ROADONE_HD55_report.json`
(spec + verification). **Always read the report** and confirm `is_volume: true`,
`watertight: true`, `body_count: 1`. If `is_volume` is false, tell the user and re-run
(usually a coincident-surface edge case — nudging `--seg` helps).

Higher `--seg` (e.g. 360) = smoother revolve but slower booleans; 240–320 is a good default.
Sidewall lettering adds a raycast-place-and-union step per glyph (tens of seconds) — expected.

### 3. Make the browser preview

```bash
python scripts/make_viewer.py ROADONE_HD55.stl --title "ROADONE HD55" \
    --subtitle "315/60R22.5 · 프린팅/몰드용" --spec "315/60R22.5 · watertight solid"
```

This writes a **self-contained** `ROADONE_HD55_viewer.html` (STL embedded, Three.js orbit
viewer). The user opens it in any browser — drag to rotate. This is the "web" half of the
deliverable; the STL is the "download" half.

### 4. Deliver

Give the user the **STL** (for slicer/print/mold), the **OBJ** (for editing/texturing), and
the **viewer HTML** (for a quick look). If a file-delivery tool is available, send all three.
State the verified facts plainly: watertight single solid, real-mm bounding box, and — if scaled —
the miniature size. Mention they can rescale in their slicer.

## Tuning sidewall lettering

Layout lives in `default_sidewall_lines()` in `scripts/generate_tire.py`. Each line is
`{text, radius_frac (0=rim … 1=tread shoulder), angle_deg, arc_deg, size_mm}`. To match a specific
tire's sidewall, adjust radii/angles/sizes there. Emboss depth is `emboss_h` (default `Ro*0.013`);
raise it for deeper relief, or pass `depth_engrave=True` to `emboss_text()` for recessed (engraved)
text instead of raised.

Sidewall text is placed per-character along an arc and unioned onto the actual surface (z found by
raycast), so it follows the sidewall bulge. Keep glyphs from overlapping neighbors by widening
`arc_deg` or shrinking `size_mm`.

## How the geometry stays printable (why this is reliable)

- The tire cross-section is a **single closed polygon** revolved 360° → inherently manifold.
- Tread lugs, wheel bore/bolt/vent holes, and raised letters are **manifold3d booleans**, which
  return clean manifolds; a light cleanup drops zero-area slivers without opening holes.
- The final mesh is verified with `is_volume` (watertight + consistent winding + positive volume)
  **after an STL round-trip**, which is the real bar for printing/molding.

See `references/tire_specs.md` for size-code parsing, tread/wheel option details, and mold tips.
