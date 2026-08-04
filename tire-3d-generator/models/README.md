# models/ (build outputs — not tracked)

STL / OBJ / viewer are **regenerated** from the pipeline, so they are gitignored
to keep the repo lean. A committed reference render + verification report for
each pattern lives in `../examples/`.

## Regenerate the ROADONE GD58 miniature

```bash
cd scripts
python generate_tire.py --size 315/60R22.5 --brand ROADONE --model GD58 \
    --tread gd58 --scale 0.20 --out ../models/ROADONE_GD58.stl
python make_viewer.py ../models/ROADONE_GD58.stl \
    --out ../models/ROADONE_GD58_viewer.html --title "ROADONE GD58"
python render_preview.py ../models/ROADONE_GD58.stl \
    --out ../examples/ROADONE_GD58_preview.png
```

Output: watertight single-body STL (`is_volume True`), editable OBJ, a
self-contained Three.js viewer, and a JSON verification report.
Use `--for casting` for silicone-mould scale compensation, `--depth-mm` to force
a measured new-tread groove depth, `--hm-seg-per-pitch 64` for high-res.
