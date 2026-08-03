# Tire specs, options, and mold tips

## Size code parsing (`parse_size`)

Metric codes `WWW/AAR RR.R` are parsed to millimetres:

- `315/60R22.5`
  - section width = **315 mm**
  - aspect = **60 %** → sidewall height = 315 × 0.60 = **189 mm**
  - rim = **22.5 in** = 571.5 mm
  - outer diameter = rim + 2 × sidewall = **949.5 mm**

The generator derives every other dimension (bead radius, max-width bulge, bead spacing,
wheel barrel width, bolt-circle, etc.) proportionally from these three numbers, so any valid
metric size produces correct proportions. Light-truck / passenger sizes like `225/45R17` work
too. Pure imperial codes (e.g. `11R22.5`) are not auto-parsed yet — convert to a metric
approximation first or extend `parse_size`.

## Tread presets (`--tread`)

Each preset is `(circumferential groove positions as fraction of tread half-width, groove
half-width [×HW], groove depth [×Ro], number of lateral lugs, lug depth [×Ro])`.

- **drive** — 4 circumferential grooves + 72 lateral lugs. Heavy block look (truck drive axle).
- **highway** — 5 circumferential ribs, no lateral cuts. Smooth rib/steer look.
- **block** — 3 wide grooves + 90 deep lugs. Aggressive.
- **smooth** — slick, no tread (fastest; good as a base for custom tread).

To design a new pattern, add an entry to `TREAD_PRESETS`. Circumferential detail is baked into
the revolve profile (cheap); lateral detail is boolean lug cutters (each adds cost, so keep the
count reasonable — 60–96 is plenty).

## Wheel styles (`--wheel`)

- **steel** — dished steel disc wheel: centre bore, 10 bolt holes, 5 oval vent (hand) holes,
  raised hub. Matches common 22.5" commercial steel wheels.
- **spoke** — simplified spoked/alloy look: centre bore, large ventilation cut-outs between
  spokes, bolt ring.

Bolt/vent counts are arguments to `steel_wheel()` / `spoke_wheel()` if you need to match a
specific wheel (e.g. 8-bolt).

## Scale & units

The model is built at **real millimetres**. For a miniature, pass `--scale` (e.g. `0.08` →
about an 76 mm outer diameter for a 949 mm tire) or just scale in the slicer. Volume in the
report (cm³ at the chosen scale) is a rough material estimate.

## 3D printing / mold tips

- The output is a **single watertight solid** — drop straight into a slicer.
- **Resin** printers capture tread + sidewall lettering best at miniature sizes; FDM works for
  larger prints but may lose fine lettering below ~2 mm relief.
- For a **silicone mold master**, the outer surface is what matters. Put the parting line on the
  tyre's central circumference to minimise undercuts; the sidewall lettering and tread will
  reproduce as recesses in the silicone (and back as raised detail in the cast part).
- Deeper lettering casts more reliably — raise `emboss_h` for mold masters.

## Verification (always check)

The report JSON's `verify` block must show:

```json
{ "is_volume": true, "watertight": true, "body_count": 1 }
```

`is_volume` is the real print/mold gate (watertight + consistent winding + positive volume),
checked after an STL round-trip. If it is ever false, re-run with a different `--seg` (a coincident
-surface numerical edge case); the geometry itself is sound.
