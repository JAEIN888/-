#!/usr/bin/env python3
"""
턴테이블 영상 → 360° 뷰어용 프레임 시퀀스 생성기.

물체를 한 바퀴 회전한 영상에서 프레임을 뽑아, 물체 기준으로 크롭·리사이즈해
viewer/frames/ 에 frame_000.jpg ... 형태로 저장합니다.

사용:
    pip install imageio imageio-ffmpeg pillow numpy
    python tools/extract_frames.py 영상.mp4 --count 120 --width 600

옵션:
    --count   출력 프레임 수 (기본 120). 많을수록 회전이 부드럽고 용량↑
    --width   출력 가로 픽셀 (기본 600)
    --out     출력 폴더 (기본 viewer/frames)
    --pad     크롭 여백 픽셀 (기본 12)
    --thresh  배경으로 간주할 밝기 임계값 0-255 (기본 235; 흰 배경 기준)
"""
import argparse, os, glob, tempfile, subprocess, sys

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--count", type=int, default=120)
    ap.add_argument("--width", type=int, default=600)
    ap.add_argument("--out", default="viewer/frames")
    ap.add_argument("--pad", type=int, default=12)
    ap.add_argument("--thresh", type=int, default=235)
    a = ap.parse_args()

    try:
        import imageio_ffmpeg
        import numpy as np
        from PIL import Image
    except ImportError:
        sys.exit("의존성 설치 필요: pip install imageio imageio-ffmpeg pillow numpy")

    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    tmp = tempfile.mkdtemp(prefix="frames_")
    print(f"[1/4] 프레임 추출 중… ({a.video})")
    subprocess.run([ffmpeg, "-i", a.video, "-q:v", "2",
                    os.path.join(tmp, "r_%04d.jpg"), "-y"],
                   check=True, stderr=subprocess.DEVNULL)
    files = sorted(glob.glob(os.path.join(tmp, "r_*.jpg")))
    if not files:
        sys.exit("프레임을 추출하지 못했습니다.")
    print(f"      추출된 프레임: {len(files)}")

    print("[2/4] 물체 경계(bounding box) 계산 중…")
    x0 = y0 = 10**9; x1 = y1 = -1
    for f in files[::max(1, len(files)//40)]:
        im = np.asarray(Image.open(f).convert("L"))
        ys, xs = np.where(im < a.thresh)
        if len(xs) == 0:
            continue
        x0 = min(x0, xs.min()); x1 = max(x1, xs.max())
        y0 = min(y0, ys.min()); y1 = max(y1, ys.max())
    W, H = Image.open(files[0]).size
    x0 = max(0, x0 - a.pad); y0 = max(0, y0 - a.pad)
    x1 = min(W, x1 + a.pad); y1 = min(H, y1 + a.pad)
    print(f"      crop = ({x0},{y0})-({x1},{y1})")

    scale = a.width / (x1 - x0)
    out_w = a.width
    out_h = round((y1 - y0) * scale)

    print(f"[3/4] {a.count}개 프레임 선별·크롭·리사이즈 ({out_w}x{out_h})…")
    os.makedirs(a.out, exist_ok=True)
    for old in glob.glob(os.path.join(a.out, "frame_*.jpg")):
        os.remove(old)
    N = len(files)
    idxs = sorted(set(round(i * (N - 1) / (a.count - 1)) for i in range(a.count)))
    for j, i in enumerate(idxs):
        im = Image.open(files[i]).convert("RGB").crop((x0, y0, x1, y1))
        im = im.resize((out_w, out_h), Image.LANCZOS)
        im.save(os.path.join(a.out, f"frame_{j:03d}.jpg"), quality=82, optimize=True)

    print(f"[4/4] 완료 → {a.out} 에 {len(idxs)}개 프레임")
    print(f"      viewer/index.html 의 FRAME_COUNT 를 {len(idxs)} 로 맞추세요.")

if __name__ == "__main__":
    main()
