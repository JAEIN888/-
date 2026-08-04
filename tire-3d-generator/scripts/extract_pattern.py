#!/usr/bin/env python3
"""평면 트레드 사진/렌더 한 장 -> 심리스 하이트맵 패턴 등록.

    python scripts/extract_pattern.py tread.jpg --name hf31 --display HF31 \
        --grooves 5 --depth-mm 16

등록되면 곧바로 generate_tire.py --tread hf31 로 쓸 수 있다.

원리
  1. 타이어 실루엣 분리 + 조명 불균일 정규화
  2. 원주 방향 주홈을 행마다 (중심, 횡배율) 2파라미터로 정합 -> 원근 왜곡 제거
  3. 실루엣 반폭이 일정하면 정투영으로 판정 -> y = y0 + R sin(phi) 로 언랩
  4. 상호상관으로 피치 주기 측정 -> 회전당 피치 수 N
  5. 1피치 타일 추출 (깨끗한 렌더는 최적 위상 1장, 노이즈 사진은 여러 피치 중앙값)
  6. 주홈(전깊이) + 사이프(얕은 슬릿) 2단 하이트맵 생성

정확도는 원본 해상도가 좌우한다. 트레드 폭이 1500px 이상이면 사이프가 연속 곡선으로
복원되고, 500px 이하면 사이프는 점선이 된다. 자세한 내용은
references/heightmap_pipeline.md 참고.
"""
import argparse, json, os, sys
import numpy as np
import cv2
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
PATTERN_DIR = os.path.join(HERE, "..", "patterns")


# --------------------------------------------------------------------- #
def segment(gray):
    g = gray.astype(np.float32); H, W = g.shape
    corner = float(np.median([g[:20, :20].mean(), g[:20, -20:].mean(),
                              g[-20:, :20].mean(), g[-20:, -20:].mean()]))
    thr = 236 if corner > 200 else 140
    m = (cv2.GaussianBlur(g, (0, 0), max(3, W // 300)) < thr).astype(np.uint8)
    k = max(9, (W // 60) | 1)
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((k, k), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(m, 8)
    if n > 1:
        m = (lab == (1 + np.argmax(st[1:, cv2.CC_STAT_AREA]))).astype(np.uint8)
    cnts, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    m = np.zeros_like(m); cv2.drawContours(m, [max(cnts, key=cv2.contourArea)], -1, 1, -1)
    s = max(1, W // 500)
    small = cv2.resize(g, (W // s, H // s), interpolation=cv2.INTER_AREA)
    sm = cv2.resize(m, (W // s, H // s), interpolation=cv2.INTER_NEAREST)
    fill = cv2.inpaint(small.astype(np.uint8), (1 - sm).astype(np.uint8), 9,
                       cv2.INPAINT_TELEA).astype(np.float32)
    illum = cv2.resize(cv2.GaussianBlur(fill, (0, 0), max(8, W // s // 12)),
                       (W, H), interpolation=cv2.INTER_CUBIC)
    norm = np.clip(g / np.maximum(illum, 1.0), 0, 2.0); norm[m == 0] = 0
    return norm.astype(np.float32), m


def silhouette(mask):
    H, W = mask.shape
    hw = np.full(H, np.nan)
    for y in range(H):
        r = np.where(mask[y])[0]
        if len(r) > W * 0.05:
            hw[y] = (r.max() - r.min()) / 2.0
    ok = ~np.isnan(hw); ys = np.arange(H)[ok]
    y0, y1 = ys.min(), ys.max()
    core = ok & (np.arange(H) > y0 + 0.12 * (y1 - y0)) & (np.arange(H) < y1 - 0.12 * (y1 - y0))
    flat = float(np.nanstd(hw[core]) / np.nanmax(hw[core]))
    return dict(R_px=(y1 - y0) / 2.0, y0=(y1 + y0) / 2.0,
                halfwidth=float(np.nanmax(hw[core])), flatness=flat, ortho=flat < 0.015)


def find_grooves(norm, mask, n_expect):
    H, W = norm.shape
    band = slice(int(H * 0.44), int(H * 0.56))
    col = np.nanmean(np.where(mask[band] > 0, norm[band], np.nan), axis=0)
    col = np.nan_to_num(col, nan=np.nanmax(col))
    inv = np.clip(np.nanmedian(col) - col, 0, 5)
    from scipy.signal import find_peaks
    pk, pr = find_peaks(inv, prominence=0.20 * inv.max(), distance=max(6, W // 60))
    if len(pk) > n_expect:
        keep = np.argsort(pr["prominences"])[::-1][:n_expect]
        pk = np.sort(pk[keep])
    return pk.astype(float)


def fit_lateral(norm, mask, grooves):
    H, W = norm.shape
    ctr = grooves.mean()
    K = (grooves - ctr) / max(np.abs(grooves - ctr).max(), 1e-9)
    s0 = float(np.abs(grooves - ctr).max()); cx0 = float(ctr)
    dark = np.clip(np.where(mask > 0, np.nanmedian(norm[mask > 0]) - norm, 0.0), 0, 2)
    row_ok = mask.sum(1) > W * 0.05
    step = max(0.4, W / 2000.0)

    def fit_row(y, cx, s, dcx, ds):
        best = (-1, None)
        for ss in np.arange(s * (1 - ds), s * (1 + ds) + 1e-9, step):
            for cc in np.arange(cx - dcx, cx + dcx + 1e-9, step):
                p = np.round(cc + K * ss).astype(int)
                if p.min() < 3 or p.max() >= W - 3:
                    continue
                sc = float(sum(dark[y][p + k] for k in (-2, -1, 0, 1, 2)).sum())
                if sc > best[0]:
                    best = (sc, (cc, ss))
        return best[1]

    CX = np.full(H, np.nan); S = np.full(H, np.nan)
    y0 = int(H * 0.5)
    while y0 < H - 1 and not row_ok[y0]:
        y0 += 1
    CX[y0], S[y0] = fit_row(y0, cx0, s0, W * 0.03, 0.10)
    for d in (-1, 1):
        cx, s = CX[y0], S[y0]; y = y0
        while 0 <= y + d < H:
            y += d
            if not row_ok[y]:
                continue
            r = fit_row(y, cx, s, max(4.0, W * 0.008), 0.05)
            if r is None:
                break
            CX[y], S[y] = r
            cx, s = 0.4 * cx + 0.6 * r[0], 0.5 * s + 0.5 * r[1]
    ok = ~np.isnan(CX); idx = np.arange(H)[ok]
    CXs = np.poly1d(np.polyfit(idx, CX[ok], 3))(np.arange(H))
    Ss = np.poly1d(np.polyfit(idx, S[ok], 4))(np.arange(H))
    return CXs, Ss, float(np.abs(CX[ok] - CXs[idx]).mean())


def unwrap(norm, CXs, Ss, sil, lam_max, phi_max_deg=68.0):
    H, W = norm.shape
    R, Y0 = sil["R_px"], sil["y0"]
    rows = int(np.radians(phi_max_deg) * R)
    phi = np.arange(-rows, rows + 1) / R
    yy = np.clip(Y0 + R * np.sin(phi), 0, H - 1)
    TW = int(round(2 * lam_max * np.nanmax(Ss)))
    lam = np.linspace(-lam_max, lam_max, TW)
    cxg = np.interp(yy, np.arange(H), CXs); sg = np.interp(yy, np.arange(H), Ss)
    mapx = (cxg[:, None] + lam[None, :] * sg[:, None]).astype(np.float32)
    mapy = np.repeat(yy[:, None], TW, 1).astype(np.float32)
    src = np.clip(norm / np.percentile(norm[norm > 0], 96), 0, 1).astype(np.float32)
    return cv2.remap(src, mapx, mapy, cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


def measure_period(flat):
    H, W = flat.shape; c0 = H // 2; half = min(H // 3, 1400)

    def ncc(sh):
        a = flat[c0 - half:c0 + half]
        b = cv2.warpAffine(flat, np.float32([[1, 0, 0], [0, 1, -sh]]), (W, H),
                           flags=cv2.INTER_CUBIC,
                           borderMode=cv2.BORDER_REFLECT)[c0 - half:c0 + half]
        a = a - a.mean(); b = b - b.mean()
        return float((a * b).sum() / np.sqrt((a ** 2).sum() * (b ** 2).sum()))

    lo, hi = max(40, int(H * 0.015)), int(H * 0.30)
    xs = np.arange(lo, hi, max(1.0, (hi - lo) / 250)); vs = np.array([ncc(x) for x in xs])
    p = xs[int(np.argmax(vs))]
    for span in (0.15, 0.03):
        xs = np.linspace(p * (1 - span), p * (1 + span), 41)
        vs = np.array([ncc(x) for x in xs]); p = xs[int(np.argmax(vs))]
    ncc1 = float(vs.max())
    for m in (2, 4):
        xs = np.linspace(p * m * 0.985, p * m * 1.015, 41)
        vs = np.array([ncc(x) for x in xs])
        if vs.max() > 0.35:
            p = xs[int(np.argmax(vs))] / m
    return p, ncc1, float(vs.max())


def canonical(flat, period, out_rows, stack):
    H, W = flat.shape; Pi = int(round(period))
    if stack:
        n = int((H - 20) // period); start = (H - int(n * period)) // 2
        tiles = [cv2.warpAffine(flat, np.float32([[1, 0, 0], [0, 1, -(start + k * period)]]),
                                (W, H), flags=cv2.INTER_CUBIC,
                                borderMode=cv2.BORDER_REFLECT)[:Pi] for k in range(n)]
        can = np.median(np.stack(tiles), axis=0)
    else:
        c0 = H // 2
        offs = np.arange(c0 - period, c0 + 1e-9, 2.0)
        cost = [float(np.abs(flat[int(o):int(o) + Pi][0] - flat[int(o):int(o) + Pi][-1]).mean())
                for o in offs]
        o = offs[int(np.argmin(cost))]
        can = cv2.warpAffine(flat, np.float32([[1, 0, 0], [0, 1, -o]]), (W, H),
                             flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT)[:Pi]
    OW = int(round(W * out_rows / period))
    can = cv2.resize(can.astype(np.float32), (OW, out_rows), interpolation=cv2.INTER_CUBIC)
    lo, hi = np.percentile(can, [1, 99])
    return np.clip((can - lo) / max(hi - lo, 1e-6), 0, 1)


def to_height(can, depth_mm, tread_mm, draft_deg=7.0, sipe_frac=0.70, top_r_mm=0.9):
    P, W = can.shape
    pxmm = W / tread_mm
    pad = max(24, P // 6)
    cp = np.vstack([can[-pad:], can, can[:pad]])
    cp = cv2.copyMakeBorder(cp, 0, 0, pad, pad, cv2.BORDER_REPLICATE)
    main = (cp < 0.62).astype(np.uint8)
    kk = max(3, int(0.9 * pxmm) | 1)
    main = cv2.morphologyEx(main, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (kk, kk)))
    main = cv2.morphologyEx(main, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (kk, kk)))
    bh = cv2.morphologyEx(1.0 - cp, cv2.MORPH_TOPHAT,
                          cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (kk * 2 + 1, kk * 2 + 1)))
    sipe = ((bh > 0.075) & (main == 0)).astype(np.uint8)
    sipe = cv2.morphologyEx(sipe, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (max(5, kk * 3), 3)))
    n, lab, st, _ = cv2.connectedComponentsWithStats(sipe, 8)
    keep = np.zeros(n, bool)
    for i in range(1, n):
        if st[i, cv2.CC_STAT_AREA] >= 8 * kk and max(st[i, cv2.CC_STAT_WIDTH],
                                                     st[i, cv2.CC_STAT_HEIGHT]) >= 6 * kk:
            keep[i] = True
    sipe = keep[lab].astype(np.uint8)
    run = max(depth_mm * np.tan(np.radians(draft_deg)) * pxmm, 1.5)
    h = np.where(main > 0, np.clip(1.0 - cv2.distanceTransform(main, cv2.DIST_L2, 5) / run, 0, 1), 1.0)
    h = np.where((sipe > 0) & (main == 0), 1.0 - sipe_frac, h)
    dl = cv2.distanceTransform((1 - np.maximum(main, sipe)).astype(np.uint8), cv2.DIST_L2, 5)
    rr = top_r_mm * pxmm; band = (dl > 0) & (dl < rr)
    h[band] = np.minimum(h[band],
                         1.0 - (rr - np.sqrt(np.maximum(rr ** 2 - (rr - dl[band]) ** 2, 0))) / (depth_mm * pxmm))
    h = cv2.GaussianBlur(h.astype(np.float32), (0, 0), max(0.8, 0.25 * pxmm))
    h = np.clip(h, 0, 1)[pad:-pad, pad:-pad]
    land = (h > 0.9).mean(0)
    i0 = int(np.argmax(land > 0.35)); i1 = W - 1 - int(np.argmax(land[::-1] > 0.35))
    c = W / 2.0; half = int(min(c - i0, i1 - c))
    return h[:, int(c - half):int(c + half)], float(1 - main.mean())


# --------------------------------------------------------------------- #
def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("image")
    ap.add_argument("--name", required=True, help="패턴 ID (소문자), 예: hf31")
    ap.add_argument("--display", default=None, help="표시명, 예: HF31")
    ap.add_argument("--grooves", type=int, default=5, help="원주 방향 주홈 개수")
    ap.add_argument("--depth-mm", type=float, default=16.0, help="신품 홈 깊이 실측값이 있으면 입력")
    ap.add_argument("--tw-over-od", type=float, default=None,
                    help="트레드폭/외경. 미지정 시 정투영이면 실측, 아니면 0.25 가정")
    ap.add_argument("--pitches", type=int, default=None, help="회전당 피치 수 강제 지정")
    ap.add_argument("--rows", type=int, default=None, help="타일 세로 픽셀 (기본 자동)")
    ap.add_argument("--stack", action="store_true", help="여러 피치 중앙값 합성 (지저분한 사진용)")
    ap.add_argument("--lam", type=float, default=None, help="횡방향 범위 배수 (기본 자동)")
    a = ap.parse_args()

    print("[1/6] 실루엣 분리 + 조명 정규화")
    gray = cv2.imread(a.image, cv2.IMREAD_GRAYSCALE)
    if gray is None:
        sys.exit("이미지를 읽을 수 없음: " + a.image)
    norm, mask = segment(gray)
    sil = silhouette(mask)
    print("      실루엣 반폭 %.0fpx  반높이 %.0fpx  평탄도 %.4f -> %s"
          % (sil["halfwidth"], sil["R_px"], sil["flatness"],
             "정투영" if sil["ortho"] else "원근 있음"))

    print("[2/6] 주홈 %d개 검출 + 행별 (중심, 횡배율) 정합" % a.grooves)
    gr = find_grooves(norm, mask, a.grooves)
    if len(gr) < 2:
        sys.exit("주홈을 %d개 못 찾음 (찾은 수 %d). --grooves 값을 조정하세요." % (a.grooves, len(gr)))
    CXs, Ss, resid = fit_lateral(norm, mask, gr)
    print("      홈 위치 %s   중심 잔차 %.2f px" % (np.round(gr).astype(int).tolist(), resid))

    lam = a.lam or (sil["halfwidth"] / float(np.nanmax(Ss)))
    print("[3/6] 정투영 언랩 (횡범위 ±%.2f)" % lam)
    flat = unwrap(norm, CXs, Ss, sil, lam)

    print("[4/6] 피치 주기 측정")
    period, ncc1, ncc4 = measure_period(flat)
    N = a.pitches or int(round(2 * np.pi * sil["R_px"] / period))
    print("      주기 %.2f행  ->  회전당 피치 %d  (상호상관 1피치 %.3f / 다중 %.3f)"
          % (period, N, ncc1, ncc4))
    if ncc4 < ncc1 - 0.25:
        print("      ※ 상호상관이 배수에서 크게 떨어짐 → 가변 피치 설계로 보임. "
              "지금 타일은 평균 피치 기준입니다.")

    print("[5/6] 1피치 타일 추출 (%s)" % ("여러 피치 중앙값" if a.stack else "최적 위상 1장"))
    rows = a.rows or int(round(period / 8) * 8)
    can = canonical(flat, period, rows, a.stack)

    tw_od = a.tw_over_od
    if tw_od is None:
        tw_od = (2 * sil["halfwidth"] / (2 * sil["R_px"])) if sil["ortho"] else 0.25
        tw_od = round(float(tw_od), 4)
    print("[6/6] 하이트맵 생성 (홈 깊이 %.1fmm, TW/OD %.4f)" % (a.depth_mm, tw_od))
    tread_mm = tw_od * 1000.0
    h, land = to_height(can, a.depth_mm, tread_mm)
    # to_height() trims to the actual tread-block extent; the silhouette-based
    # ratio included the shoulder roll-off, so correct it to what was kept
    tw_od = round(float(tw_od * h.shape[1] / can.shape[1]), 4)
    print("      트레드 블록 실측 범위로 보정: TW/OD %.4f" % tw_od)

    P, W = h.shape
    d = os.path.join(PATTERN_DIR, a.name); os.makedirs(d, exist_ok=True)
    tile = "tile_%dx%d_16bit.png" % (P, W)
    Image.fromarray((h * 65535).astype(np.uint16)).save(os.path.join(d, tile))
    Image.fromarray((np.vstack([h] * 3) * 255).astype(np.uint8)).save(os.path.join(d, "preview_x3.png"))
    Image.fromarray((can * 255).astype(np.uint8)).save(os.path.join(d, "unwrapped.png"))
    seam = float(np.abs(h[0] - h[-1]).max()); inner = float(np.abs(np.diff(h, axis=0)).max())
    meta = dict(display_name=a.display or a.name.upper(), pitches=int(N),
                tread_width_over_od=tw_od, groove_depth_mm=a.depth_mm,
                land_ratio=round(land, 3), tile=tile, tile_px=[P, W],
                pitch_over_tread_width=P / W,
                projection="orthographic" if sil["ortho"] else "perspective",
                source=os.path.basename(a.image),
                source_px=[int(gray.shape[1]), int(gray.shape[0])],
                seam_max_dh=round(seam, 4), interior_max_dh=round(inner, 4),
                ncc_1pitch=round(ncc1, 3), ncc_multi=round(ncc4, 3),
                confidence=dict(
                    pitches="MEASURED" if a.pitches is None else "USER",
                    tread_width="MEASURED (orthographic)" if sil["ortho"] else "ASSUMED",
                    depth="USER" if a.depth_mm != 16.0 else "ESTIMATE — 실측값으로 교체 권장"))
    json.dump(meta, open(os.path.join(d, "pattern.json"), "w"), indent=2, ensure_ascii=False)
    print()
    print("등록 완료: patterns/%s  (타일 %dx%d, 이음매 %.4f vs 내부 %.4f, 육해비 %.3f)"
          % (a.name, P, W, seam, inner, land))
    print("바로 사용:  python scripts/generate_tire.py --size 315/60R22.5 "
          "--brand ROADONE --model %s --tread %s --scale 0.2 --out %s.stl"
          % (meta["display_name"], a.name, a.name.upper()))


if __name__ == "__main__":
    main()
