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
| Tread pattern | `--tread` | `rd35` | **등록된 실제 패턴** (`gd58`/`hd55`/`trh302` …) 또는 파라메트릭 프리셋 (`drive`/`highway`/`block`/`smooth`). `--list-patterns` 로 확인. |
| Groove depth | `--depth-mm` | 패턴 등록값 | 실측 신품 트레드 깊이가 있으면 지정. |
| Purpose | `--for` | `display` | `casting` = 실리콘 몰드용으로 슬릿·각인을 축척 보정. |
| Tread resolution | `--hm-seg-per-pitch` | `24` | 하이트맵 모드 원주 분할/피치. 24=미니어처, 64=고해상. |
| Wheel style | `--wheel` | `steel` | `steel` (disc, 10 bolt + 5 vent holes) or `spoke`. |
| Output scale | `--scale` | `1.0` | Real size is in mm; miniature e.g. `0.08`. |
| No lettering | `--no-sidewall-text` | off | Skip sidewall emboss. |

Only the size is strictly required. If the user gives a brand/model, emboss it; otherwise skip.

### 1.5 실제 패턴을 쓸지 결정 (중요)

`--list-patterns` 로 등록된 패턴을 먼저 확인한다. 등록돼 있으면 **반드시 그쪽을 쓴다** —
파라메트릭 프리셋은 박스 근사라 HF31과 HF01을 구분할 수 없다. 등록된 패턴은 실제 트레드
사진을 계측해 만든 하이트맵이라 사이프까지 재현된다.

```bash
python scripts/generate_tire.py --list-patterns
# <Pattern gd58  34 pitches  TW/OD 0.2419  depth 20.0mm>
# <Pattern hd55  47 pitches  TW/OD 0.2924  depth 15.5mm>
```

사용자가 원하는 패턴이 목록에 없으면 **평면 트레드 사진을 요청**하고 등록한다.

```bash
python scripts/extract_pattern.py tread.jpg --name hf31 --display HF31 \
    --grooves 5 --depth-mm 16
```

사진 요구조건 — **트레드 폭 1500px 이상, 정면(수직) 촬영, 고른 조명.**
해상도가 낮으면 사이프가 점선으로 끊긴다. 흙·마킹은 자동 제거되니 신경 쓰지 않아도 된다.
등록 후 `patterns/<name>/pattern.json` 의 `confidence` 블록을 읽고, `ESTIMATE`/`ASSUMED`
항목은 사용자에게 그대로 알려줄 것. 특히 **홈 깊이는 사진으로 잴 수 없다.**

### 2. Generate the model

```bash
# 실제 패턴 + 판촉물 미니어처(1:5)
python scripts/generate_tire.py --size 315/60R22.5 --brand ROADONE --model HD55 \
    --tread hd55 --wheel steel --scale 0.20 --out ROADONE_HD55.stl

# 실리콘 몰드용 (슬릿·각인이 모델 크기 기준으로 자동 보정됨)
python scripts/generate_tire.py --size 315/60R22.5 --brand ROADONE --model HD55 \
    --tread hd55 --scale 0.20 --for casting --out HD55_cast.stl
```

This writes `ROADONE_HD55.stl`, `ROADONE_HD55.obj`, and `ROADONE_HD55_report.json`
(spec + verification). **Always read the report** and confirm `is_volume: true`,
`watertight: true`, `body_count: 1`. If `is_volume` is false, tell the user and re-run
(usually a coincident-surface edge case — nudging `--seg` helps).

하이트맵 모드에서는 `--seg` 대신 `--hm-seg-per-pitch` 가 트레드 해상도를 정한다
(24 = 미니어처, 64 = 고해상). 사이드월은 글리프 불리언이 아니라 변위로 새기므로
빠르다 — 1:5 미니어처 전체가 약 25초.

파라메트릭 프리셋 모드에서는 기존대로 `--seg` 240–320이 적당하고,
사이드월 각인은 글리프마다 레이캐스트+유니온이라 수십 초 걸린다.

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

## 판촉물 미니어처 기본값 (이 스킬의 주 용도)

목표는 **브랜드 인식 + 패턴 구분**이지 규격 정확도가 아니다. 기본으로 이렇게 간다.

- `--scale 0.20` (외경 약 190 mm) 또는 `0.125` (약 119 mm)
- 등록된 실제 패턴 사용, `--wheel steel`
- 사이드월 각인 켜기 — **ROADONE 시그니처가 완성품에서 읽혀야 한다.**
  각인 깊이는 모델 크기 기준 0.5 mm가 되도록 축척에 맞춰 자동으로 잡힌다.
  절대 원본 비율 그대로 축소하지 말 것 (1:5에서 0.2 mm가 되어 안 보인다).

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

## 검증에서 확인할 것

`_report.json` 에서 `is_volume: true`, `watertight: true`, `body_count: 1` 세 개를 반드시 확인하고
사용자에게 그대로 전달한다. 하이트맵 모드는 불리언이 아니라 변위라 위상이 깨지지 않으며,
휠 결합 불리언 한 번만 쓴다.

## 참고 문서

- `references/heightmap_pipeline.md` — 하이트맵 계측 원리, 사진 요구조건, 정확도 한계,
  가변 피치, 실리콘 캐스팅 보정, watertight가 유지되는 이유
- `references/tire_specs.md` — 규격 코드 파싱, 트레드/휠 옵션, 몰드 팁
