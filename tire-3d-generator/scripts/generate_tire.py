#!/usr/bin/env python3
"""
Tire 3D Generator — 규격(예: 315/60R22.5)으로 프린팅/몰드용 타이어+휠 3D 모델 생성.

핵심 원리: 타이어+휠은 회전 대칭체이므로, 닫힌 단면 프로파일을 revolve 하고
불리언으로 트레드/휠 홀을 가공하면 항상 watertight·매니폴드·단일 solid가 나온다.
사이드월 각인(브랜드/모델/규격)은 글리프를 양각 프리즘으로 만들어 표면에 union 한다.

출력: STL(프린팅) + OBJ(편집) + 검증 리포트(JSON).

사용:
  pip install trimesh manifold3d numpy scipy shapely matplotlib networkx
  python generate_tire.py --size 315/60R22.5 --brand ROADONE --model HD55 \
      --tread drive --wheel steel --out tire.stl

주요 옵션은 build_args() 참고. --scale 로 미니어처 크기 축소.
"""
import argparse, json, math, os, sys
import numpy as np
import trimesh

try:
    import tread_heightmap as HM          # height-map tread engine (real patterns)
except Exception:                          # pragma: no cover
    HM = None


# ----------------------------- 규격 파싱 -----------------------------
def parse_size(size):
    """'315/60R22.5' → 치수(mm) 딕셔너리. 뒷면 없는 단일 규격 표기 지원."""
    s = size.upper().replace(" ", "")
    import re
    m = re.match(r"(\d+)/(\d+)R([\d.]+)", s)
    if not m:
        raise ValueError(f"규격 형식을 인식할 수 없음: {size} (예: 315/60R22.5)")
    section_w = float(m.group(1))            # 단면폭 mm
    aspect = float(m.group(2)) / 100.0       # 편평비
    rim_in = float(m.group(3))               # 림 지름(inch)
    rim_d = rim_in * 25.4
    sidewall_h = section_w * aspect
    outer_d = rim_d + 2 * sidewall_h
    return dict(size=size, section_w=section_w, aspect=aspect, rim_in=rim_in,
                rim_d=rim_d, sidewall_h=sidewall_h, outer_d=outer_d,
                Ro=outer_d / 2, rb=rim_d / 2, HW=section_w / 2)


# ----------------------------- revolve 유틸 -----------------------------
def revolve(profile, seg):
    """닫힌 2D 프로파일 (r,z)를 z축 둘레로 360° 회전 → 매니폴드 솔리드."""
    P = np.asarray(profile, float)
    n = len(P)
    ang = np.linspace(0, 2 * math.pi, seg, endpoint=False)
    cos, sin = np.cos(ang), np.sin(ang)
    V = np.empty((seg * n, 3))
    for a in range(seg):
        V[a * n:(a + 1) * n, 0] = P[:, 0] * cos[a]
        V[a * n:(a + 1) * n, 1] = P[:, 0] * sin[a]
        V[a * n:(a + 1) * n, 2] = P[:, 1]
    F = []
    for a in range(seg):
        a2 = (a + 1) % seg
        for i in range(n):
            i2 = (i + 1) % n
            F.append([a * n + i, a2 * n + i, a2 * n + i2])
            F.append([a * n + i, a2 * n + i2, a * n + i2])
    m = trimesh.Trimesh(vertices=V, faces=F, process=True)
    m.fix_normals()
    return m


def clamp(v, a, b):
    return a if v < a else b if v > b else v


# ----------------------------- 타이어 단면 -----------------------------
def tire_profile(d, groove_zs_frac, groove_hw, groove_dp):
    """검증된 순서(원본 make_tire_stl)의 닫힌 단면. 점 순서가 self-intersect 하지 않도록
    반드시: 우측숄더 → 우측사이드월→비드 → 내경 → 좌측비드→사이드월→숄더 → 크라운(+→-)."""
    Ro, rb, HW = d["Ro"], d["rb"], d["HW"]
    Z_TREAD = HW * 0.775          # ≈122 (HW=157.5)
    Z_SW = HW                     # 최대폭
    Z_BEAD = HW * 0.724           # ≈114
    r_sw = rb + (Ro - rb) * 0.594  # ≈398
    r_mid = rb + (Ro - rb) * 0.352  # ≈352
    r_sh = Ro - Ro * 0.0295         # 숄더
    # 크라운 해상도를 높이고, 원주 그루브를 '납작한 바닥 + 가파른 벽'의 사다리꼴로
    # 파서 눈에 확 들어오게 한다(둥근 홈은 흐릿해 보임).
    crown = []
    for z in np.linspace(Z_TREAD, -Z_TREAD, 300):
        r = Ro - Ro * 0.0126 * (z / Z_TREAD) ** 2
        for gzf in groove_zs_frac:
            gz = gzf * Z_TREAD
            dd = abs(z - gz)
            if dd < groove_hw:
                if dd < groove_hw * 0.62:          # 평평한 바닥
                    r -= groove_dp
                else:                               # 가파른 벽
                    r -= groove_dp * (1.0 - (dd - groove_hw * 0.62) / (groove_hw * 0.38))
        crown.append((r, z))
    right = [(r_sh, Z_TREAD + 4), (r_sw, Z_SW), (r_mid, (Z_SW + Z_BEAD) / 2),
             (rb + 16, Z_BEAD + 4), (rb, Z_BEAD)]
    inner = [(rb, -Z_BEAD)]
    left = [(rb + 16, -Z_BEAD - 4), (r_mid, -(Z_SW + Z_BEAD) / 2),
            (r_sw, -Z_SW), (r_sh, -Z_TREAD - 4)]
    prof = right + inner + left + crown
    return prof, Z_TREAD, Z_SW, Z_BEAD


# 트레드 패턴 스펙 — 실제 ROADONE 패턴의 성격을 타입별로 재현.
#   grooves : 원주 그루브 위치(Z_TREAD 비율). 세로 홈 → 열(rib/column) 형성.
#   ghw/gdp : 그루브 반폭(HW비율)/깊이(Ro비율).
#   lugs    : 횡방향 러그(블록) 절삭 밴드 목록. 각 밴드:
#             n=개수, w=홈폭(Ro비율), depth=깊이(Ro비율),
#             z=[z0,z1] 절삭 축방향 대역(Z_TREAD 비율), tilt=기울기(도, 셰브론).
TREAD_PRESETS = {
    # HF31 — 스티어/하이웨이 리브: 곧은 세로 홈 5줄, 횡러그 없음(매끈 직선형).
    "hf31": dict(grooves=[-0.72, -0.36, 0.36, 0.72], ghw=0.05, gdp=0.05, lugs=[]),
    # RD35 — 드라이브 클로즈드 블록: 세로 홈 5줄 + 곧은 횡홈으로 사각 블록.
    "rd35": dict(grooves=[-0.66, -0.33, 0.33, 0.66], ghw=0.052, gdp=0.044,
                 lugs=[dict(n=58, w=0.015, depth=0.044, z=[-0.74, 0.74], tilt=0)]),
    # GD58 — 온/오프 오픈 러그: 크고 굵은 러그, 넓고 깊은 홈, 열린 숄더, 방향성 V.
    #   센터를 굵은 V(적은 개수·넓은 홈)로, 숄더는 큰 열린 블록으로.
    "gd58": dict(grooves=[-0.56, 0.0, 0.56], ghw=0.055, gdp=0.06,
                 lugs=[dict(n=17, w=0.055, depth=0.075, z=[0.04, 0.56], tilt=33),
                       dict(n=17, w=0.055, depth=0.075, z=[-0.56, -0.04], tilt=-33),
                       dict(n=17, w=0.07, depth=0.075, z=[0.55, 1.06], tilt=10),
                       dict(n=17, w=0.07, depth=0.075, z=[-1.06, -0.55], tilt=-10)]),
    "smooth": dict(grooves=[], ghw=0.0, gdp=0.0, lugs=[]),
}
# 별칭
TREAD_PRESETS["drive"] = TREAD_PRESETS["rd35"]
TREAD_PRESETS["highway"] = TREAD_PRESETS["hf31"]
TREAD_PRESETS["block"] = TREAD_PRESETS["rd35"]
TREAD_PRESETS["lug"] = TREAD_PRESETS["gd58"]


def lug_cutters(d, Z_TREAD, lug):
    """한 러그 밴드의 절삭 커터 배열. tilt로 셰브론, z대역으로 위치 지정."""
    Ro = d["Ro"]
    n = lug["n"]
    if n <= 0:
        return []
    z0, z1 = lug["z"][0] * Z_TREAD, lug["z"][1] * Z_TREAD
    zc, zl = (z0 + z1) / 2, abs(z1 - z0) + Ro * 0.01
    depth = lug["depth"] * Ro
    w = lug["w"] * Ro
    inner, outer = Ro - depth, Ro + Ro * 0.05
    rad_len = outer - inner
    Rc = (inner + outer) / 2
    tilt = math.radians(lug.get("tilt", 0))
    T = trimesh.transformations
    base = trimesh.creation.box(extents=[rad_len, w, zl])
    cutters = []
    for k in range(n):
        th = 2 * math.pi * k / n
        c = base.copy()
        if tilt:
            c.apply_transform(T.rotation_matrix(tilt, [1, 0, 0]))  # 반경축 기준 기울임 → 대각(셰브론)
        c.apply_transform(T.rotation_matrix(th, [0, 0, 1]))
        c.apply_translation([Rc * math.cos(th), Rc * math.sin(th), zc])
        cutters.append(c)
    return cutters


def all_lug_cutters(d, Z_TREAD, spec):
    cutters = []
    for lug in spec.get("lugs", []):
        cutters += lug_cutters(d, Z_TREAD, lug)
    return cutters


# ----------------------------- 휠 -----------------------------
def steel_wheel(d, seg, bolt_holes=10, vent_holes=5):
    rb = d["rb"]
    barrel_w = d["section_w"] * 0.72
    tf = rb * 0.05
    prof = [(rb, barrel_w / 2), (rb + tf, barrel_w / 2 + 8), (rb + tf, barrel_w / 2 - 6),
            (rb - 4, barrel_w / 2 - 18), (rb - 4, -(barrel_w / 2 - 18)),
            (rb + tf, -(barrel_w / 2 - 6)), (rb + tf, -(barrel_w / 2 + 8)),
            (rb, -barrel_w / 2), (rb - 30, -barrel_w / 2 + 10), (rb - 30, barrel_w / 2 - 10)]
    barrel = revolve(prof, seg)
    dish_off = -d["section_w"] * 0.13
    plate_t = d["rim_d"] * 0.042
    plate = trimesh.creation.cylinder(radius=rb - 24, height=plate_t, sections=seg)
    plate.apply_translation([0, 0, dish_off])
    hub = trimesh.creation.cylinder(radius=rb * 0.42, height=plate_t + 34, sections=seg)
    hub.apply_translation([0, 0, dish_off + 8])
    wheel = trimesh.boolean.union([barrel, plate, hub], engine='manifold')
    thru = d["Ro"]
    cutters = []
    bore = trimesh.creation.cylinder(radius=rb * 0.33, height=thru, sections=seg)
    bore.apply_translation([0, 0, dish_off]); cutters.append(bore)
    bcd = rb * 0.586
    for k in range(bolt_holes):
        th = 2 * math.pi * k / bolt_holes
        c = trimesh.creation.cylinder(radius=rb * 0.052, height=thru, sections=28)
        c.apply_translation([bcd * math.cos(th), bcd * math.sin(th), dish_off]); cutters.append(c)
    hh = rb * 0.75
    for k in range(vent_holes):
        th = 2 * math.pi * k / vent_holes + math.pi / vent_holes
        c = trimesh.creation.cylinder(radius=rb * 0.16, height=thru, sections=40)
        c.apply_scale([1.0, 1.5, 1.0])
        T = trimesh.transformations
        c.apply_transform(T.rotation_matrix(th + math.pi / 2, [0, 0, 1]))
        c.apply_translation([hh * math.cos(th), hh * math.sin(th), dish_off]); cutters.append(c)
    return trimesh.boolean.difference([wheel] + cutters, engine='manifold')


def spoke_wheel(d, seg, spokes=5):
    """간단한 스포크형 휠(대체 스타일)."""
    rb = d["rb"]
    disc_t = d["rim_d"] * 0.05
    dish_off = -d["section_w"] * 0.1
    disc = trimesh.creation.cylinder(radius=rb - 6, height=disc_t, sections=seg)
    disc.apply_translation([0, 0, dish_off])
    hub = trimesh.creation.cylinder(radius=rb * 0.4, height=disc_t + 30, sections=seg)
    hub.apply_translation([0, 0, dish_off + 6])
    wheel = trimesh.boolean.union([disc, hub], engine='manifold')
    cutters = []
    thru = d["Ro"]
    bore = trimesh.creation.cylinder(radius=rb * 0.3, height=thru, sections=seg)
    bore.apply_translation([0, 0, dish_off]); cutters.append(bore)
    # 스포크 사이 큰 홀
    rr = rb * 0.62
    for k in range(spokes):
        th = 2 * math.pi * k / spokes + math.pi / spokes
        c = trimesh.creation.cylinder(radius=rb * 0.22, height=thru, sections=44)
        c.apply_scale([1.0, 1.7, 1.0])
        T = trimesh.transformations
        c.apply_transform(T.rotation_matrix(th, [0, 0, 1]))
        c.apply_translation([rr * math.cos(th), rr * math.sin(th), dish_off]); cutters.append(c)
    # 볼트홀
    for k in range(spokes * 2):
        th = 2 * math.pi * k / (spokes * 2)
        c = trimesh.creation.cylinder(radius=rb * 0.045, height=thru, sections=24)
        c.apply_translation([rb * 0.5 * math.cos(th), rb * 0.5 * math.sin(th), dish_off]); cutters.append(c)
    return trimesh.boolean.difference([wheel] + cutters, engine='manifold')


# ----------------------------- 사이드월 각인 -----------------------------
def glyph_polygon(ch, size_mm, font=None):
    """문자 → shapely Polygon(구멍 포함). 공백/미지원은 None."""
    if ch.strip() == "":
        return None
    from matplotlib.textpath import TextPath
    from matplotlib.font_manager import FontProperties
    from shapely.geometry import Polygon
    from shapely.ops import unary_union
    fp = FontProperties(family="DejaVu Sans", weight="bold")
    tp = TextPath((0, 0), ch, size=size_mm, prop=fp)
    polys = tp.to_polygons()
    if not polys:
        return None
    rings = [np.asarray(p) for p in polys if len(p) >= 3]
    if not rings:
        return None
    # 면적 기준으로 외곽/구멍 구분
    from shapely.geometry import Polygon as SP
    shapes = []
    for r in rings:
        try:
            shapes.append(SP(r))
        except Exception:
            pass
    if not shapes:
        return None
    # 큰 것을 외곽, 그 안에 든 것을 구멍으로
    shapes.sort(key=lambda s: s.area, reverse=True)
    result = None
    for s in shapes:
        s = s.buffer(0)
        result = s if result is None else (result.symmetric_difference(s) if result.contains(s) else result.union(s))
    return result


def emboss_text(mesh, d, lines, seg, emboss_h=None, depth_engrave=False):
    """
    lines: [{"text":..., "radius_frac":.., "angle_deg":.., "size_mm":.., "arc_deg":..}]
    각 문자를 프리즘으로 만들어 사이드월(+z 바깥면)에 union(양각) 또는 difference(음각).
    표면 z는 레이캐스트로 찾아 정확히 안착시킨다.
    """
    from shapely.geometry import Polygon
    Ro = d["Ro"]
    if emboss_h is None:
        emboss_h = Ro * 0.013
    z_top = mesh.bounds[1, 2] + 10
    glyph_meshes = []
    for ln in lines:
        s = ln["text"]
        R = d["rb"] + (Ro - d["rb"]) * ln.get("radius_frac", 0.62)
        a0 = math.radians(ln.get("angle_deg", 0))
        arc = math.radians(ln.get("arc_deg", 60))
        size_mm = ln.get("size_mm", Ro * 0.06)
        n = len(s)
        for i, ch in enumerate(s):
            poly = glyph_polygon(ch, size_mm)
            if poly is None or poly.is_empty:
                continue
            frac = (i - (n - 1) / 2) / max(n - 1, 1)
            th = a0 - frac * arc
            # 표면 z 찾기(레이캐스트, 없으면 근사)
            x, y = R * math.cos(th), R * math.sin(th)
            try:
                locs, _, _ = mesh.ray.intersects_location([[x, y, z_top]], [[0, 0, -1]])
                z_surf = float(locs[:, 2].max()) if len(locs) else d["HW"] * 0.8
            except Exception:
                z_surf = d["HW"] * 0.8
            try:
                prism = trimesh.creation.extrude_polygon(poly, height=emboss_h + 6)
            except Exception:
                continue
            # 글리프 중심 정렬
            prism.apply_translation([-poly.centroid.x, -poly.centroid.y, 0])
            T = trimesh.transformations
            # 접선 방향 회전(문자 세로축=반경 방향)
            prism.apply_transform(T.rotation_matrix(th - math.pi / 2, [0, 0, 1]))
            # 표면에 안착(밑면을 표면 안쪽으로 6mm 박아 union 결합 보장)
            prism.apply_translation([x, y, z_surf - 6])
            glyph_meshes.append(prism)
    if not glyph_meshes:
        return mesh
    # 글자끼리 닿아 불리언이 깨지는 경우를 대비해 하나씩 안전하게 결합(실패한 글자는 건너뜀).
    result = mesh
    for prism in glyph_meshes:
        if not prism.is_volume:
            prism.merge_vertices(); prism.fix_normals()
            if not prism.is_volume:
                continue
        try:
            if depth_engrave:
                result = trimesh.boolean.difference([result, prism], engine='manifold')
            else:
                result = trimesh.boolean.union([result, prism], engine='manifold')
        except Exception:
            continue
    return result


def default_sidewall_lines(d, brand, model):
    Ro = d["Ro"]
    lines = []
    if brand:
        lines.append(dict(text=brand, radius_frac=0.72, angle_deg=0, arc_deg=60, size_mm=Ro * 0.072))
    lines.append(dict(text=d["size"], radius_frac=0.88, angle_deg=54, arc_deg=42, size_mm=Ro * 0.034))
    lines.append(dict(text="ALL STEEL RADIAL TUBELESS", radius_frac=0.55, angle_deg=-3, arc_deg=54, size_mm=Ro * 0.022))
    if model:
        lines.append(dict(text=model, radius_frac=0.66, angle_deg=-90, arc_deg=24, size_mm=Ro * 0.066))
    return lines


# ----------------------------- cleanup -----------------------------
def cleanup(m):
    m.merge_vertices()
    m.update_faces(m.nondegenerate_faces())
    m.update_faces(m.unique_faces())
    m.remove_unreferenced_vertices()
    m.fill_holes()
    m.fix_normals()
    if m.body_count > 1:
        m = max(m.split(only_watertight=False), key=lambda p: abs(p.volume))
    return m


# ----------------------------- build -----------------------------
def build(size, brand="", model="", tread="drive", wheel="steel",
          sidewall_text=True, seg=320, scale=1.0,
          depth_mm=None, hm_seg_per_pitch=24, purpose="display",
          hm_tread=220, hm_side=90, polish=0.0):
    d = parse_size(size)

    # ---------------- height-map mode (real photographed pattern) ----------
    if HM is not None and tread in HM.list_patterns():
        pat = HM.load_pattern(tread)
        print(f"[1/4] 하이트맵 패턴 '{pat.display_name}' 로드 "
              f"({pat.pitches} 피치/회전, TW/OD {pat.tread_width_over_od:.4f})")
        height = None
        if purpose == "casting":
            print(f"[--] 실리콘 캐스팅 보정 (축척 {scale:g}) — 슬릿 폭·깊이 재계산")
            height = HM.for_casting(pat, scale=scale, od_mm=d["outer_d"])
        relief = mmpp = None
        if sidewall_text and (brand or model):
            import sidewall_relief as SR
            relief, mmpp = SR.build(R_out=d["Ro"], brand=brand or "",
                                    pattern=model or "", tyre_size=size,
                                    r_min=d["rb"] + 0.06 * d["Ro"])
        # the ROADONE signature must stay legible ON THE FINISHED MODEL,
        # so the relief is specified at model scale and divided by the scale
        want = 0.55 if purpose == "casting" else 0.50
        emb = max(d["Ro"] * 0.0020, want / max(scale, 1e-6))
        print(f"[2/4] 크라운 각인 + 사이드월 양각 (원주 분할 {pat.pitches*hm_seg_per_pitch})")
        tire = HM.heightmap_tire(d, pat, seg=pat.pitches * hm_seg_per_pitch,
                                 depth_mm=depth_mm, height=height,
                                 n_tread=hm_tread, n_should=28, n_side=hm_side,
                                 sidewall_relief=relief, sw_mm_per_px=mmpp,
                                 sw_emboss_mm=emb, polish=polish)
        print(f"[3/4] {wheel} 휠 생성 및 결합…")
        wh = steel_wheel(d, min(seg, 240)) if wheel == "steel" else spoke_wheel(d, min(seg, 240))
        model_mesh = trimesh.boolean.union([tire, wh], engine="manifold")
        model_mesh = cleanup(model_mesh)
        model_mesh.apply_translation(-model_mesh.center_mass)
        if scale != 1.0:
            model_mesh.apply_scale(scale)
        print("[4/4] 완료")
        d = dict(d); d["pattern"] = pat.name; d["pattern_meta"] = pat.meta
        return model_mesh, d

    # ---------------- parametric preset mode (original) --------------------
    spec = TREAD_PRESETS.get(tread, TREAD_PRESETS["rd35"])
    ghw = spec["ghw"] * d["HW"]
    gdp = spec["gdp"] * d["Ro"]
    print(f"[1/5] 타이어 단면 생성 ({size}, 외경 {d['outer_d']:.0f}mm)…")
    prof, Z_TREAD, Z_SW, Z_BEAD = tire_profile(d, spec["grooves"], ghw, gdp)
    tire = revolve(prof, seg)
    cutters = all_lug_cutters(d, Z_TREAD, spec)
    if cutters:
        print(f"[2/5] 트레드 러그 절삭 ({len(cutters)}개)…")
        tire = trimesh.boolean.difference([tire] + cutters, engine='manifold')
    print(f"[3/5] {wheel} 휠 생성…")
    wh = steel_wheel(d, seg) if wheel == "steel" else spoke_wheel(d, seg)
    print("[4/5] 결합…")
    model_mesh = trimesh.boolean.union([tire, wh], engine='manifold')
    model_mesh = cleanup(model_mesh)
    if sidewall_text and (brand or model):
        print("[5/5] 사이드월 각인…")
        model_mesh = emboss_text(model_mesh, d, default_sidewall_lines(d, brand, model), seg)
        model_mesh = cleanup(model_mesh)
    else:
        print("[5/5] 각인 생략")
    model_mesh.apply_translation(-model_mesh.center_mass)
    if scale != 1.0:
        model_mesh.apply_scale(scale)
    return model_mesh, d


def verify(m):
    return dict(is_volume=bool(m.is_volume), watertight=bool(m.is_watertight),
                body_count=int(m.body_count), faces=int(len(m.faces)),
                bbox_mm=[round(float(x), 2) for x in m.extents],
                volume_cm3=round(float(m.volume) / 1000, 2) if m.is_volume else None)


def build_args():
    ap = argparse.ArgumentParser()
    ap.add_argument("--size", default="315/60R22.5", help="예: 315/60R22.5")
    ap.add_argument("--brand", default="")
    ap.add_argument("--model", default="")
    hm_names = HM.list_patterns() if HM else []
    ap.add_argument("--tread", default="rd35",
                    choices=sorted(set(TREAD_PRESETS) | set(hm_names)),
                    help="파라메트릭 프리셋 또는 등록된 하이트맵 패턴 (%s)"
                         % (", ".join(hm_names) or "없음"))
    ap.add_argument("--wheel", default="steel", choices=["steel", "spoke"])
    ap.add_argument("--no-sidewall-text", action="store_true")
    ap.add_argument("--seg", type=int, default=320)
    ap.add_argument("--scale", type=float, default=1.0, help="미니어처: 예 0.08")
    ap.add_argument("--out", default="tire.stl")
    ap.add_argument("--depth-mm", type=float, default=None,
                    help="홈 깊이(mm) 강제 지정. 미지정 시 패턴 등록값")
    ap.add_argument("--for", dest="purpose", default="display",
                    choices=["display", "casting"],
                    help="casting: 실리콘 몰드용으로 슬릿 폭·깊이·구배 재계산")
    ap.add_argument("--hm-seg-per-pitch", type=int, default=24,
                    help="하이트맵 모드 원주 분할/피치 (24=미니어처, 64=고해상)")
    ap.add_argument("--list-patterns", action="store_true",
                    help="등록된 하이트맵 패턴 목록 출력 후 종료")
    ap.add_argument("--polish", type=float, default=0.0,
                    help="트레드 표면 '사포질' 강도 = 원주방향 블러 시그마(타일 행). "
                         "0=끄기, 3~4=권장 (계단·톱니 제거, 사이프는 유지)")
    return ap


def main():
    a = build_args().parse_args()
    if getattr(a, "list_patterns", False):
        for n in (HM.list_patterns() if HM else []):
            print(HM.load_pattern(n))
        return
    m, d = build(a.size, a.brand, a.model, a.tread, a.wheel,
                 not a.no_sidewall_text, a.seg, a.scale,
                 depth_mm=a.depth_mm, hm_seg_per_pitch=a.hm_seg_per_pitch,
                 purpose=a.purpose, polish=a.polish)
    rep = verify(m)
    m.export(a.out)
    base = os.path.splitext(a.out)[0]
    m.export(base + ".obj")
    with open(base + "_report.json", "w") as f:
        json.dump({"spec": d, "verify": rep, "params": vars(a)}, f, ensure_ascii=False, indent=2)
    print("\n=== 검증 ===")
    for k, v in rep.items():
        print(f"  {k}: {v}")
    print(f"\n저장: {a.out} / {base}.obj / {base}_report.json")
    if not rep["is_volume"]:
        print("경고: is_volume=False — 슬라이서에서 재확인 필요")


if __name__ == "__main__":
    main()
