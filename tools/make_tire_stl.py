#!/usr/bin/env python3
"""
ROADONE HD55 (315/60R22.5) 트럭 드라이브 타이어 + 스틸 디스크 휠
파라메트릭 3D 모델 생성기 → 3D 프린팅 / 몰드 제작용 STL/OBJ.

특징:
  - 회전 대칭 프로파일을 revolve 하여 방수(watertight)·매니폴드 솔리드 생성
  - 원주 방향 그루브 + 횡방향 러그(블록) 트레드
  - 스틸 디스크 휠: 중앙 보어 + 볼트홀 10 + 통풍(핸드)홀 5, 디시(dish) 형상
  - 실제 규격(mm) 비율로 생성. 미니어처 크기는 --scale 로 축소

사용:
  pip install trimesh manifold3d numpy
  python tools/make_tire_stl.py --out tire_hd55.stl --seg 320 --scale 0.05
"""
import argparse, math
import numpy as np
import trimesh


# ------------------------- 규격(mm) : 315/60R22.5 -------------------------
RIM_D   = 22.5 * 25.4          # 571.5  림 지름
SECT_W  = 315.0               # 단면폭
ASPECT  = 0.60
SW_H    = SECT_W * ASPECT      # 189  사이드월 높이
OUT_D   = RIM_D + 2 * SW_H     # 949.5 외경
Ro      = OUT_D / 2            # 474.75 외반경
rb      = RIM_D / 2            # 285.75 비드(내)반경

HW      = SECT_W / 2           # 157.5 최대 반폭
Z_BEAD  = 114.0               # 비드 반간격(≈림폭/2)
Z_TREAD = 122.0               # 트레드 반폭
Z_SW    = HW                  # 사이드월 최대폭 위치


def revolve_closed_profile(profile, seg):
    """닫힌 2D 프로파일 (r,z) 리스트를 z축 둘레로 360° 회전 → 매니폴드 솔리드."""
    P = np.asarray(profile, dtype=np.float64)
    n = len(P)
    ang = np.linspace(0, 2 * math.pi, seg, endpoint=False)
    cos, sin = np.cos(ang), np.sin(ang)
    verts = np.empty((seg * n, 3))
    for a in range(seg):
        verts[a * n:(a + 1) * n, 0] = P[:, 0] * cos[a]
        verts[a * n:(a + 1) * n, 1] = P[:, 0] * sin[a]
        verts[a * n:(a + 1) * n, 2] = P[:, 1]
    faces = []
    for a in range(seg):
        a2 = (a + 1) % seg
        for i in range(n):
            i2 = (i + 1) % n
            v00 = a * n + i;  v01 = a * n + i2
            v10 = a2 * n + i; v11 = a2 * n + i2
            faces.append([v00, v10, v11])
            faces.append([v00, v11, v01])
    m = trimesh.Trimesh(vertices=verts, faces=faces, process=True)
    m.fix_normals()
    return m


def tire_profile():
    """타이어 고무 단면(닫힌 폴리곤, r-z 평면). 원주 그루브를 프로파일에 반영."""
    # 크라운(트레드) 곡선: z=±Z_TREAD 사이, 반경 Ro 근처, 살짝 라운드 + 원주 그루브
    groove_zs = [-88, -40, 40, 88]   # 원주 그루브 중심 z
    groove_hw = 12                    # 그루브 반폭
    groove_dp = 20                    # 그루브 깊이
    crown = []
    zs = np.linspace(Z_TREAD, -Z_TREAD, 120)
    for z in zs:
        # 크라운 크라운 아치(가장자리로 갈수록 살짝 내려감)
        r = Ro - 6.0 * (z / Z_TREAD) ** 2
        # 원주 그루브
        for gz in groove_zs:
            if abs(z - gz) < groove_hw:
                r -= groove_dp * math.cos((z - gz) / groove_hw * math.pi / 2) ** 2
        crown.append((r, z))

    # 오른쪽 숄더 → 사이드월 → 비드 (z: +Z_TREAD 위쪽에서 아래로)
    right = [
        (Ro - 14, Z_TREAD + 4),      # 숄더
        (r_sw := 398.0, Z_SW),        # 사이드월 최대폭 bulge
        (352.0, (Z_SW + Z_BEAD) / 2),
        (rb + 16, Z_BEAD + 4),        # 비드 토
        (rb, Z_BEAD),                 # 비드 (내반경)
    ]
    # 내측(비드→비드) : 타이어 내경 실린더 벽
    inner = [(rb, -Z_BEAD)]
    left = [
        (rb + 16, -Z_BEAD - 4),
        (352.0, -(Z_SW + Z_BEAD) / 2),
        (398.0, -Z_SW),
        (Ro - 14, -Z_TREAD - 4),
    ]
    prof = crown + right[::-1]        # crown(+→-) 시작이 +Z_TREAD 이므로 오른쪽을 뒤집어 이어붙임
    # 위 구성이 헷갈리므로 명시적으로 순서 재구성:
    prof = []
    prof += [(Ro - 14, Z_TREAD + 4)]
    prof += right[1:]                 # 사이드월→비드 (오른쪽)
    prof += inner                     # 내경 벽 (오른쪽 비드 → 왼쪽 비드)
    prof += left                      # 왼쪽 비드→사이드월→숄더
    prof += crown                     # 크라운 (+Z_TREAD → -Z_TREAD)  ← 왼쪽 숄더와 연결
    # 중복/방향 정리: 닫힌 루프가 되도록 그대로 사용
    return prof


def lateral_grooves(seg_count, n_blocks, depth):
    """트레드에 횡방향 러그 그루브(블록)를 만드는 커터 박스 리스트."""
    cutters = []
    box = trimesh.creation.box(extents=[depth * 2 + 40, 10.0, (Z_TREAD) * 2 + 10])
    for k in range(n_blocks):
        th = 2 * math.pi * k / n_blocks
        c = box.copy()
        # 트레드 바깥면에 살짝 파고들도록 반경 Ro 위치에 배치
        T = trimesh.transformations
        rot = T.rotation_matrix(th, [0, 0, 1])
        mv = T.translation_matrix([ (Ro + depth) * math.cos(th),
                                     (Ro + depth) * math.sin(th), 0])
        c.apply_transform(rot)
        c.apply_transform(mv)
        cutters.append(c)
    return cutters


def steel_wheel(seg):
    """스틸 디스크 휠: 배럴(플랜지) + 디시 플레이트 + 허브 + 홀."""
    barrel_w = 228.6              # 림 폭(9인치)
    # 림 배럴: rb 근처의 짧은 실린더(플랜지 립 포함) - 닫힌 프로파일 revolve
    tflange = 14
    prof = [
        (rb,        barrel_w/2),
        (rb+tflange, barrel_w/2 + 8),
        (rb+tflange, barrel_w/2 - 6),
        (rb-4,      barrel_w/2 - 18),
        (rb-4,     -(barrel_w/2 - 18)),
        (rb+tflange, -(barrel_w/2 - 6)),
        (rb+tflange, -(barrel_w/2 + 8)),
        (rb,       -barrel_w/2),
        (rb-30,    -barrel_w/2 + 10),
        (rb-30,     barrel_w/2 - 10),
    ]
    barrel = revolve_closed_profile(prof, seg)

    # 디시 플레이트(휠 디스크): 살짝 안쪽으로 오프셋된 원판
    dish_off = -40.0
    plate_t  = 24.0
    plate = trimesh.creation.cylinder(radius=rb-24, height=plate_t, sections=seg)
    plate.apply_translation([0,0,dish_off])

    # 중앙 허브(돌출)
    hub = trimesh.creation.cylinder(radius=120, height=plate_t+34, sections=seg)
    hub.apply_translation([0,0,dish_off+8])

    wheel = trimesh.boolean.union([barrel, plate, hub], engine='manifold')

    # --- 홀 뚫기 ---
    cutters=[]
    thru = 400  # 관통 깊이
    # 중앙 보어
    bore = trimesh.creation.cylinder(radius=112/1.0*0.9, height=thru, sections=seg)
    bore = trimesh.creation.cylinder(radius=95, height=thru, sections=seg)
    bore.apply_translation([0,0,dish_off])
    cutters.append(bore)
    # 볼트홀 10 (BCD ~335 → r≈167.5)
    bcd_r=167.5
    for k in range(10):
        th=2*math.pi*k/10
        c=trimesh.creation.cylinder(radius=15, height=thru, sections=32)
        c.apply_translation([bcd_r*math.cos(th), bcd_r*math.sin(th), dish_off])
        cutters.append(c)
    # 통풍(핸드)홀 5 : 큰 타원형, r≈215
    hh_r=215.0
    for k in range(5):
        th=2*math.pi*k/5 + math.pi/5
        c=trimesh.creation.cylinder(radius=46, height=thru, sections=48)
        c.apply_scale([1.0,1.5,1.0])  # 타원
        T=trimesh.transformations
        c.apply_transform(T.rotation_matrix(th+math.pi/2,[0,0,1]))
        c.apply_translation([hh_r*math.cos(th), hh_r*math.sin(th), dish_off])
        cutters.append(c)

    wheel = trimesh.boolean.difference([wheel] + cutters, engine='manifold')
    return wheel


def cleanup(m):
    """안전한 최소 정리: 중복 정점 병합 + 면적0(축퇴) 면 제거 → 깨끗한 단일 매니폴드.
    구멍을 내지 않도록 면적 임계값을 쓰지 않고 완전 축퇴 면만 제거한다."""
    m.merge_vertices()
    m.update_faces(m.nondegenerate_faces())
    m.update_faces(m.unique_faces())
    m.remove_unreferenced_vertices()
    m.fill_holes()
    m.fix_normals()
    return m


def build(seg=320, n_blocks=64, groove_depth=16):
    print("[1/4] 타이어 솔리드 생성…")
    tire = revolve_closed_profile(tire_profile(), seg)

    print("[2/4] 횡방향 트레드 러그 절삭…")
    cutters = lateral_grooves(seg, n_blocks, groove_depth)
    tire = trimesh.boolean.difference([tire] + cutters, engine='manifold')

    print("[3/4] 스틸 휠 생성…")
    wheel = steel_wheel(seg)

    print("[4/4] 타이어+휠 결합 및 정리…")
    model = trimesh.boolean.union([tire, wheel], engine='manifold')
    model = cleanup(model)
    return model


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--out", default="tire_hd55.stl")
    ap.add_argument("--seg", type=int, default=320)
    ap.add_argument("--blocks", type=int, default=64)
    ap.add_argument("--groove", type=float, default=16.0)
    ap.add_argument("--scale", type=float, default=1.0, help="출력 스케일(미니어처: 예 0.05)")
    a=ap.parse_args()

    m=build(a.seg, a.blocks, a.groove)
    if a.scale!=1.0:
        m.apply_scale(a.scale)
    m.apply_translation(-m.center_mass)
    print("watertight:", m.is_watertight, " volume>0:", m.volume>0,
          " verts:", len(m.vertices), " faces:", len(m.faces))
    m.export(a.out)
    print("저장:", a.out, " 바운딩(mm):", np.round(m.extents,2))

if __name__=="__main__":
    main()
