# 진행 상태 (이어가기용 핸드오프)

## 목표
ROADONE **판촉물용 타이어 미니어처 3D 생성기**(클로드 스킬).
규격보다 **브랜드 인식 + 패턴 구분**이 핵심. 프린팅/몰드용 watertight STL + 웹 뷰어 출력.

## 두 가지 필수조건 — 둘 다 해결됨
1. **트레드 패턴이 패턴별로 뚜렷이 구분·선명** → ✅ 하이트맵 각인으로 해결. 사이프까지 재현.
2. **사이드월(ROADONE 시그니처) 명확** → ✅ 각인 깊이를 **모델 크기 기준**으로 자동 보정.

---

## 이번에 해결한 것 (이전 "미해결" 항목)

이전 상태: *"파라메트릭 박스로는 실제 디테일 재현 한계. 해결책 = 실제 평면 트레드 사진을
하이트맵으로 변환해 크라운에 새김."* — **구현 완료.**

### 새 파일
- `scripts/tread_heightmap.py` — 하이트맵 트레드 엔진. 크라운 반경 변위 + 사이드월 양각.
  불리언 없이 위상 유지. 실리콘 캐스팅 축척 보정(`for_casting`) 포함.
- `scripts/extract_pattern.py` — **사진 1장 → 패턴 자동 등록.** 실루엣 분리, 조명 정규화,
  주홈 정합, 투영 판별, 언랩, 주기 측정, 타일 추출, 하이트맵 생성까지 전자동.
- `scripts/sidewall_relief.py` — 사이드월 각인 릴리프(원호 배치 문자 + 장식 밴드) 생성.
  타이어 크기에 비례해 자동 스케일.
- `references/heightmap_pipeline.md` — 계측 원리, 사진 요구조건, 정확도 한계, 가변 피치,
  캐스팅 보정, watertight 유지 원리.
- `patterns/` — 패턴 라이브러리. 하이트맵 타일 + `pattern.json`(수치 + 신뢰도).

### `generate_tire.py` 변경
- `--tread` 가 **등록된 실제 패턴 이름**을 받으면 하이트맵 모드로 동작 (기존 프리셋도 유지).
- `--depth-mm` / `--for casting` / `--hm-seg-per-pitch` / `--list-patterns` 추가.
- 사이드월 각인 깊이가 축척에 따라 자동 조정 (모델 기준 0.5 mm 확보).

### 등록된 패턴 3종

| 패턴 | 계열 | 피치/회전 | TW/외경 | 육해비 | 원본 | 신뢰도 |
|---|---|---|---|---|---|---|
| `hd55` | 하이웨이 드라이브 리브 | **47** | 0.2924 | 74.0 % | 정투영 렌더 8000×6000 | 피치·트레드폭 **실측** |
| `gd58` | 온/오프 믹스드 러그 | 34 | 0.2419 | 66.6 % | 정면 렌더 475×1200 | 피치 적합 ±1 |
| `trh302` | 하이웨이 드라이브 리브 | 57 | 0.2500 | 67.7 % | 실물 사진 960×960 | 피치·트레드폭 **가정** |

HD55는 원본이 완전 정투영(실루엣 평탄도 0.0008)이라 역산 외경이 규격값과 **0.9 % 이내**로
일치했다. 계측이 맞았다는 독립적 근거.

### 검증 (실행 확인 완료)
```
python scripts/generate_tire.py --size 315/60R22.5 --brand ROADONE --model HD55 \
    --tread hd55 --scale 0.20 --out ROADONE_HD55.stl
→ is_volume True / watertight True / body_count 1 / 외경 189.9 mm / 25초
```
3개 패턴 모두 `is_volume True`, 오일러 수 0(토러스), 단일 바디.

---

## 남은 것

- **홈 깊이는 전부 추정치.** 사진으로는 잴 수 없다. 신품 트레드 깊이 실측값을 받으면
  `--depth-mm` 로 즉시 반영된다(하이트맵 재생성 불필요).
- **가변 피치 미반영.** HD55는 상호상관 감쇠로 가변 피치 설계임이 확인됐다(1피치 0.815 →
  8피치 0.455). 지금은 평균 피치 균일 타일. 판촉물·렌더링용으로는 무관하나 몰드 도면용은 별도 작업.
- **패턴 추가 필요.** HF31, HF01, RD35 등은 아직 파라메트릭 프리셋뿐. 평면 트레드 사진을
  받으면 `extract_pattern.py` 로 30분 내 등록 가능.
- `trh302` 는 저해상 사진 기반이라 사이프가 점선이고 우측 숄더를 좌측 미러링으로 채웠다.
  고해상 재촬영 시 재등록 권장.

## 이번 세션(2026-08-04) 작업
- 하이트맵 파이프라인 전체를 **레포에 반영**(그동안 설치된 스킬에만 있던 상태를 git 커밋).
  - `scripts/tread_heightmap.py`, `extract_pattern.py`, `sidewall_relief.py`, 갱신된
    `generate_tire.py`, `references/heightmap_pipeline.md`, `patterns/{gd58,hd55,trh302}`.
- **GD58 하이트맵을 크라운에 새겨 실제 모델 생성·검증 완료** (315/60R22.5, ROADONE, scale 0.20):
  `is_volume True / watertight True / body_count 1 / faces 725,488 / 외경 189.9 mm`.
  참고 렌더 `examples/ROADONE_GD58_preview.png`, 리포트 `examples/ROADONE_GD58_report.json`.
- `sidewall_relief.py` 폰트 해석 견고화: 콘덴스드 폰트 없으면 Bold→matplotlib 번들 DejaVu로 폴백
  (시스템에 DejaVuSansCondensed-Bold 가 없던 문제 해결). 각인 파이프라인 무설정 동작.
- 의존성 없는 프리뷰 렌더러 추가(`scripts/render_preview.py`, numpy z-buffer). GPU/OpenGL 불필요.
- 대용량 빌드 출력(STL/OBJ/뷰어)은 `.gitignore` 처리 — `scripts/generate_tire.py` 로 재생성.
  첨부 사진이 도착하면 여기서 `extract_pattern.py` 로 GD58 재추출 후 동일 파이프라인 적용.

## ⚠️ 파일 전송 주의 (변경 없음)
- 원격 클라우드 세션이라 **PC 로컬폴더·OneDrive·경로는 접근 불가.**
- **채팅 붙여넣기는 디스크에 저장 안 됨** → 반드시 **파일 첨부(드래그앤드롭 / 📎)**.
- 참고: 이번 요청 때 첨부하셨다는 GD58 사진은 세션 디스크에 도달하지 않았고(`/mnt/attach` 비어 있음),
  기존에 추출·등록된 GD58 타일로 진행했다. 새 고해상 사진을 파일첨부로 올리면 재추출 가능.

## 브랜치
`claude/gd58-tire-tread-heightmap-aqfrle` (구 `claude/3d-rendering-program-kjo3es` 이어받음, 동일 커밋에서 분기)
