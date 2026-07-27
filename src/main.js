/*  Depth3D Studio — 2D 이미지 → 깊이 기반 고품질 3D 렌더링
 *  소스 이미지를 그대로 3D 표면에 텍스처로 입히는 것을 기본 동작으로 한다.
 *  - 깊이(depth)는 이미지에서 자동 추정하거나, 별도 깊이맵 업로드로 대체
 *  - 추정된 깊이로 평면 메시를 변위(displacement)시켜 입체화
 *  - 원본 사진을 컬러 텍스처로 그대로 매핑 → 사진이 살아있는 입체감
 */
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';

/* ---------------- 상태 ---------------- */
const state = {
  depth: 0.35, smooth: 2, edge: 0.5, res: 400,
  invert: false, mode: 'textured', light: 1.0, shine: 0.2,
  bg: 'studio', rotate: false, parallax: true,
  depthMode: 'auto',
};
let img = null;              // 원본 이미지 (HTMLImageElement)
let uploadedDepth = null;    // 업로드된 깊이맵 (선택)
let depthData = null;        // Float32Array (정규화 0~1), 가까울수록 큰 값
let depthW = 0, depthH = 0;

/* ---------------- Three 기본 ---------------- */
const wrap = document.getElementById('canvas-wrap');
const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, preserveDrawingBuffer: true });
renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
renderer.outputColorSpace = THREE.SRGBColorSpace;
wrap.appendChild(renderer.domElement);

const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(42, 1, 0.01, 100);
camera.position.set(0, 0, 3.1);

const controls = new OrbitControls(camera, renderer.domElement);
controls.enableDamping = true;
controls.dampingFactor = 0.08;
controls.minDistance = 1.2;
controls.maxDistance = 8;

/* 조명 */
const ambient = new THREE.AmbientLight(0xffffff, 0.55);
const key = new THREE.DirectionalLight(0xffffff, 1.6);
key.position.set(2, 2.5, 4);
const fill = new THREE.DirectionalLight(0x9db4ff, 0.6);
fill.position.set(-3, -1, 2);
const rim = new THREE.DirectionalLight(0xffffff, 0.5);
rim.position.set(0, 3, -4);
scene.add(ambient, key, fill, rim);

let mesh = null;
let texture = null;
let depthTexture = null;

/* ---------------- 배경 ---------------- */
function applyBg() {
  const wrapEl = document.getElementById('stage');
  const map = {
    studio: 'radial-gradient(120% 120% at 50% 0%,#141826 0%,#0b0d12 60%)',
    dark: '#07080b', light: '#e9ecf2', transparent: 'transparent',
  };
  wrapEl.style.background = map[state.bg];
  renderer.setClearAlpha(state.bg === 'transparent' ? 0 : 1);
}

/* ---------------- 깊이 추정 ----------------
 * 단일 사진에서 깊이 정답을 얻을 수는 없으므로, 인지적으로 자연스러운
 * 근사 깊이를 만든다:
 *  - 휘도(luminance) 기반 base: 밝은 영역을 약간 앞으로
 *  - 중심 가중(vignette): 피사체가 보통 중앙/하단에 오므로 중앙을 앞으로
 *  - 저주파 성분 위주(대비의 국소 평균)로 잡아 노이즈로 인한 울퉁불퉁함 억제
 * 이후 edge-aware 스무딩(양방향 근사)으로 경계는 살리고 면은 매끈하게.
 */
function estimateDepthFromImage(image, W, H) {
  const c = document.createElement('canvas');
  c.width = W; c.height = H;
  const ctx = c.getContext('2d', { willReadFrequently: true });
  ctx.drawImage(image, 0, 0, W, H);
  const px = ctx.getImageData(0, 0, W, H).data;

  const lum = new Float32Array(W * H);
  for (let i = 0, p = 0; i < W * H; i++, p += 4) {
    lum[i] = (0.2126 * px[p] + 0.7152 * px[p + 1] + 0.0722 * px[p + 2]) / 255;
  }
  // 국소 평균으로 저주파화 (박스 블러 반경 R)
  const low = boxBlur(lum, W, H, Math.max(2, Math.round(Math.min(W, H) / 50)));

  const out = new Float32Array(W * H);
  const cx = W / 2, cy = H * 0.55; // 중심을 살짝 아래로
  const maxR = Math.hypot(cx, cy);
  for (let y = 0; y < H; y++) {
    for (let x = 0; x < W; x++) {
      const i = y * W + x;
      const r = Math.hypot(x - cx, y - cy) / maxR;   // 0(중심)~1(모서리)
      const vign = 1 - r * r;                          // 중앙 앞으로
      // 밝기 + 중심 가중 혼합
      const d = 0.55 * low[i] + 0.45 * vign;
      out[i] = d;
    }
  }
  normalize(out);
  return out;
}

function depthFromUploadedMap(image, W, H) {
  const c = document.createElement('canvas');
  c.width = W; c.height = H;
  const ctx = c.getContext('2d', { willReadFrequently: true });
  ctx.drawImage(image, 0, 0, W, H);
  const px = ctx.getImageData(0, 0, W, H).data;
  const out = new Float32Array(W * H);
  for (let i = 0, p = 0; i < W * H; i++, p += 4) {
    out[i] = (px[p] + px[p + 1] + px[p + 2]) / (3 * 255); // 흰색=가까움
  }
  normalize(out);
  return out;
}

/* 박스 블러 (분리형) */
function boxBlur(src, W, H, R) {
  if (R <= 0) return src.slice();
  const tmp = new Float32Array(W * H);
  const out = new Float32Array(W * H);
  const norm = 1 / (2 * R + 1);
  for (let y = 0; y < H; y++) {
    let acc = 0;
    for (let x = -R; x <= R; x++) acc += src[y * W + clamp(x, 0, W - 1)];
    for (let x = 0; x < W; x++) {
      tmp[y * W + x] = acc * norm;
      acc += src[y * W + clamp(x + R + 1, 0, W - 1)] - src[y * W + clamp(x - R, 0, W - 1)];
    }
  }
  for (let x = 0; x < W; x++) {
    let acc = 0;
    for (let y = -R; y <= R; y++) acc += tmp[clamp(y, 0, H - 1) * W + x];
    for (let y = 0; y < H; y++) {
      out[y * W + x] = acc * norm;
      acc += tmp[clamp(y + R + 1, 0, H - 1) * W + x] - tmp[clamp(y - R, 0, H - 1) * W + x];
    }
  }
  return out;
}

/* edge-aware 스무딩: 색 경계(그래디언트 큰 곳)는 덜 흐리게 */
function edgeAwareSmooth(depth, guideLum, W, H, iters, edgeKeep) {
  let d = depth;
  for (let it = 0; it < iters; it++) {
    const nd = new Float32Array(W * H);
    for (let y = 0; y < H; y++) {
      for (let x = 0; x < W; x++) {
        const i = y * W + x;
        let sum = d[i], wsum = 1;
        const g0 = guideLum[i];
        // 4이웃
        const nb = [[1,0],[-1,0],[0,1],[0,-1]];
        for (const [dx, dy] of nb) {
          const nx = clamp(x + dx, 0, W - 1), ny = clamp(y + dy, 0, H - 1);
          const j = ny * W + nx;
          const diff = Math.abs(guideLum[j] - g0);
          // 색 차이가 크면 가중치↓ (edgeKeep 클수록 경계 강하게 보존)
          const w = Math.exp(-diff * diff * (8 + edgeKeep * 60));
          sum += d[j] * w; wsum += w;
        }
        nd[i] = sum / wsum;
      }
    }
    d = nd;
  }
  return d;
}

function normalize(a) {
  let mn = Infinity, mx = -Infinity;
  for (let i = 0; i < a.length; i++) { if (a[i] < mn) mn = a[i]; if (a[i] > mx) mx = a[i]; }
  const range = mx - mn || 1;
  for (let i = 0; i < a.length; i++) a[i] = (a[i] - mn) / range;
}
const clamp = (v, a, b) => v < a ? a : v > b ? b : v;

/* ---------------- 메시 빌드 ---------------- */
function buildDepth() {
  if (!img) return;
  // 처리 해상도(성능): 긴 변 기준으로 다운샘플
  const maxDim = 640;
  const ar = img.width / img.height;
  let W = maxDim, H = Math.round(maxDim / ar);
  if (H > maxDim) { H = maxDim; W = Math.round(maxDim * ar); }
  depthW = W; depthH = H;

  // guide 휘도 (edge-aware용)
  const gc = document.createElement('canvas');
  gc.width = W; gc.height = H;
  const gctx = gc.getContext('2d', { willReadFrequently: true });
  gctx.drawImage(img, 0, 0, W, H);
  const gpx = gctx.getImageData(0, 0, W, H).data;
  const guide = new Float32Array(W * H);
  for (let i = 0, p = 0; i < W * H; i++, p += 4)
    guide[i] = (0.2126 * gpx[p] + 0.7152 * gpx[p + 1] + 0.0722 * gpx[p + 2]) / 255;

  let d = (state.depthMode === 'upload' && uploadedDepth)
    ? depthFromUploadedMap(uploadedDepth, W, H)
    : estimateDepthFromImage(img, W, H);

  if (state.smooth > 0) d = edgeAwareSmooth(d, guide, W, H, state.smooth, state.edge);
  normalize(d);
  if (state.invert) for (let i = 0; i < d.length; i++) d[i] = 1 - d[i];

  depthData = d;
  buildMesh();
}

function sampleDepth(u, v) {
  // u,v in [0,1]; 이미지 좌표계(위→아래)
  const x = clamp(Math.round(u * (depthW - 1)), 0, depthW - 1);
  const y = clamp(Math.round((1 - v) * (depthH - 1)), 0, depthH - 1);
  return depthData[y * depthW + x];
}

function buildMesh() {
  if (mesh) { scene.remove(mesh); mesh.geometry.dispose(); if (mesh.material.map !== texture) mesh.material.dispose(); }

  const ar = img.width / img.height;
  const plane = 2.0;                    // 화면상 크기
  const w = ar >= 1 ? plane : plane * ar;
  const h = ar >= 1 ? plane / ar : plane;
  const segX = Math.round(state.res * (ar >= 1 ? 1 : ar));
  const segY = Math.round(state.res * (ar >= 1 ? 1 / ar : 1));

  const geo = new THREE.PlaneGeometry(w, h, segX, segY);
  const pos = geo.attributes.position;
  const uv = geo.attributes.uv;
  for (let i = 0; i < pos.count; i++) {
    const u = uv.getX(i), v = uv.getY(i);
    const dz = (sampleDepth(u, v) - 0.5) * state.depth * 2.0;
    pos.setZ(i, dz);
  }
  geo.computeVertexNormals();

  let material;
  if (state.mode === 'wire') {
    material = new THREE.MeshBasicMaterial({ color: 0x6b8afd, wireframe: true });
  } else if (state.mode === 'depthmap') {
    material = new THREE.MeshBasicMaterial({ map: getDepthTexture() });
  } else if (state.mode === 'relief') {
    material = new THREE.MeshStandardMaterial({
      color: 0xcfd6e6, roughness: 1 - state.shine, metalness: state.shine * 0.4,
    });
  } else { // textured (기본) — 원본 사진을 그대로 입힘
    material = new THREE.MeshStandardMaterial({
      map: texture, roughness: 1 - state.shine * 0.9, metalness: state.shine * 0.15,
    });
  }

  mesh = new THREE.Mesh(geo, material);
  scene.add(mesh);
  document.getElementById('empty').style.display = 'none';
}

function getDepthTexture() {
  const c = document.createElement('canvas');
  c.width = depthW; c.height = depthH;
  const ctx = c.getContext('2d');
  const imgd = ctx.createImageData(depthW, depthH);
  for (let i = 0; i < depthW * depthH; i++) {
    const val = Math.round(depthData[i] * 255);
    imgd.data[i * 4] = imgd.data[i * 4 + 1] = imgd.data[i * 4 + 2] = val;
    imgd.data[i * 4 + 3] = 255;
  }
  ctx.putImageData(imgd, 0, 0);
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  return t;
}

/* ---------------- 이미지 로드 ---------------- */
function loadImage(fileOrUrl, isDepth = false) {
  const url = typeof fileOrUrl === 'string' ? fileOrUrl : URL.createObjectURL(fileOrUrl);
  const im = new Image();
  im.crossOrigin = 'anonymous';
  im.onload = () => {
    if (isDepth) {
      uploadedDepth = im;
      showLoading('깊이맵 적용 중…'); setTimeout(() => { buildDepth(); hideLoading(); }, 30);
      return;
    }
    img = im;
    texture = new THREE.Texture(im);
    texture.colorSpace = THREE.SRGBColorSpace;
    texture.anisotropy = renderer.capabilities.getMaxAnisotropy();
    texture.needsUpdate = true;
    showLoading('깊이 계산 중…');
    setTimeout(() => { buildDepth(); fitView(); hideLoading(); }, 30);
  };
  im.onerror = () => { hideLoading(); alert('이미지를 불러오지 못했습니다.'); };
  im.src = url;
}

/* ---------------- 뷰 ---------------- */
function fitView() {
  controls.target.set(0, 0, 0);
  camera.position.set(0, 0, 3.1);
  controls.update();
}
function resize() {
  const r = wrap.getBoundingClientRect();
  renderer.setSize(r.width, r.height, false);
  camera.aspect = r.width / r.height;
  camera.updateProjectionMatrix();
}
window.addEventListener('resize', resize);

/* 마우스 패럴랙스 */
let mx = 0, my = 0;
wrap.addEventListener('pointermove', (e) => {
  const r = wrap.getBoundingClientRect();
  mx = ((e.clientX - r.left) / r.width - 0.5) * 2;
  my = ((e.clientY - r.top) / r.height - 0.5) * 2;
});

/* 애니메이션 */
function tick() {
  requestAnimationFrame(tick);
  if (mesh && state.rotate) mesh.rotation.y += 0.006;
  if (mesh && state.parallax && !state.rotate) {
    mesh.rotation.y += (mx * 0.28 - mesh.rotation.y) * 0.06;
    mesh.rotation.x += (my * 0.18 - mesh.rotation.x) * 0.06;
  }
  key.intensity = 1.6 * state.light;
  fill.intensity = 0.6 * state.light;
  ambient.intensity = 0.55 * (0.6 + state.light * 0.4);
  controls.update();
  renderer.render(scene, camera);
}

/* ---------------- 로딩 UI ---------------- */
const loadingEl = document.getElementById('loading');
function showLoading(t) { document.getElementById('loadTxt').textContent = t; loadingEl.style.display = 'flex'; }
function hideLoading() { loadingEl.style.display = 'none'; }

/* ---------------- 컨트롤 바인딩 ---------------- */
const $ = (id) => document.getElementById(id);
function bindRange(id, key, vId, fmt = (v) => v, rebuild = 'mesh') {
  const el = $(id), lbl = $(vId);
  el.addEventListener('input', () => {
    state[key] = parseFloat(el.value);
    if (lbl) lbl.textContent = fmt(state[key]);
    if (!img) return;
    if (rebuild === 'depth') { showLoading('재계산 중…'); setTimeout(() => { buildDepth(); hideLoading(); }, 10); }
    else buildMesh();
  });
}
bindRange('depth', 'depth', 'vDepth', v => v.toFixed(2), 'mesh');
bindRange('smooth', 'smooth', 'vSmooth', v => String(v), 'depth');
bindRange('edge', 'edge', 'vEdge', v => v.toFixed(2), 'depth');
bindRange('res', 'res', 'vRes', v => String(v), 'mesh');
bindRange('light', 'light', 'vLight', v => v.toFixed(1), 'none');
bindRange('shine', 'shine', 'vShine', v => v.toFixed(2), 'mesh');

$('invert').addEventListener('change', e => { state.invert = e.target.checked; if (img) { showLoading('재계산 중…'); setTimeout(() => { buildDepth(); hideLoading(); }, 10); } });
$('mode').addEventListener('change', e => { state.mode = e.target.value; if (img) buildMesh(); });
$('bg').addEventListener('change', e => { state.bg = e.target.value; applyBg(); });
$('rotate').addEventListener('change', e => { state.rotate = e.target.checked; });
$('parallax').addEventListener('change', e => { state.parallax = e.target.checked; });

/* 깊이 소스 세그먼트 */
document.querySelectorAll('#depthMode button').forEach(b => {
  b.addEventListener('click', () => {
    document.querySelectorAll('#depthMode button').forEach(x => x.classList.remove('on'));
    b.classList.add('on');
    state.depthMode = b.dataset.m;
    $('depthUploadRow').style.display = state.depthMode === 'upload' ? 'block' : 'none';
    if (img && state.depthMode === 'auto') { showLoading('재계산 중…'); setTimeout(() => { buildDepth(); hideLoading(); }, 10); }
  });
});

/* 업로드 */
const drop = $('drop'), fileInput = $('file');
drop.addEventListener('click', () => fileInput.click());
fileInput.addEventListener('change', e => { if (e.target.files[0]) loadImage(e.target.files[0]); });
['dragover','dragenter'].forEach(ev => drop.addEventListener(ev, e => { e.preventDefault(); drop.classList.add('hot'); }));
['dragleave','drop'].forEach(ev => drop.addEventListener(ev, e => { e.preventDefault(); drop.classList.remove('hot'); }));
drop.addEventListener('drop', e => { const f = e.dataTransfer.files[0]; if (f && f.type.startsWith('image/')) loadImage(f); });
// 전체 화면 드롭도 허용
wrap.addEventListener('dragover', e => e.preventDefault());
wrap.addEventListener('drop', e => { e.preventDefault(); const f = e.dataTransfer.files[0]; if (f && f.type.startsWith('image/')) loadImage(f); });

$('depthUploadBtn').addEventListener('click', () => $('depthFile').click());
$('depthFile').addEventListener('change', e => { if (e.target.files[0]) loadImage(e.target.files[0], true); });

/* 내보내기 / 뷰 */
$('shot').addEventListener('click', () => {
  renderer.render(scene, camera);
  const a = document.createElement('a');
  a.download = 'depth3d.png';
  a.href = renderer.domElement.toDataURL('image/png');
  a.click();
});
$('reset').addEventListener('click', fitView);
$('fitBtn').addEventListener('click', fitView);
$('menuBtn').addEventListener('click', () => $('panel').classList.toggle('open'));

/* ---------------- 시작 ---------------- */
applyBg();
resize();
tick();
