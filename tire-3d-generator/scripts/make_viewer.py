#!/usr/bin/env python3
"""
STL → 자기완결(self-contained) 웹 3D 뷰어 HTML 생성.
STL을 base64로 페이지에 내장하고 Three.js(STLLoader)로 표시. 드래그 회전/줌.
브라우저에서 파일만 열면 되고, 외부 파일 의존 없음.

사용:
  python make_viewer.py model.stl --out viewer.html --title "ROADONE HD55"
"""
import argparse, base64, os


HTML = """<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>__TITLE__ · 3D 미리보기</title>
<style>
  :root{--bg0:#0b0e14;--bg1:#161c28;--ink:#e9eef7;--muted:#8b94a7;--accent:#6f9bff}
  *{box-sizing:border-box;margin:0}
  html,body{height:100%;background:radial-gradient(130% 120% at 50% -10%,#1b2432,#0b0e14 60%);
    color:var(--ink);font-family:-apple-system,"Segoe UI","Malgun Gothic",Roboto,sans-serif;overflow:hidden}
  header{position:fixed;top:0;left:0;right:0;z-index:5;padding:16px 20px;text-align:center;pointer-events:none}
  header h1{font-size:16px;font-weight:600;letter-spacing:.02em}
  header p{font-size:11.5px;color:var(--muted);margin-top:4px}
  #c{position:fixed;inset:0}
  .spec{position:fixed;left:16px;bottom:16px;z-index:5;font-size:11px;color:var(--muted);
    background:rgba(12,16,22,.55);border:1px solid rgba(120,140,180,.16);border-radius:10px;
    padding:10px 12px;backdrop-filter:blur(6px);line-height:1.7}
  .spec b{color:var(--ink);font-weight:600}
  .hint{position:fixed;right:16px;bottom:16px;z-index:5;font-size:11px;color:var(--muted)}
  #load{position:fixed;inset:0;display:flex;align-items:center;justify-content:center;z-index:9;
    background:var(--bg0);color:var(--muted);font-size:13px}
</style></head>
<body>
  <header><h1>__TITLE__</h1><p>__SUBTITLE__</p></header>
  <div id="c"></div>
  <div class="spec">__SPEC__</div>
  <div class="hint">드래그=회전 · 휠=줌 · 우클릭=이동</div>
  <div id="load">3D 모델 불러오는 중…</div>
<script type="importmap">
{"imports":{"three":"https://unpkg.com/three@0.161.0/build/three.module.js",
"three/addons/":"https://unpkg.com/three@0.161.0/examples/jsm/"}}
</script>
<script type="module">
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { STLLoader } from 'three/addons/loaders/STLLoader.js';

const B64="__STL_B64__";
const bin=atob(B64), buf=new Uint8Array(bin.length);
for(let i=0;i<bin.length;i++) buf[i]=bin.charCodeAt(i);

const el=document.getElementById('c');
const renderer=new THREE.WebGLRenderer({antialias:true});
renderer.setPixelRatio(Math.min(devicePixelRatio,2));
renderer.setSize(innerWidth,innerHeight); el.appendChild(renderer.domElement);
const scene=new THREE.Scene();
const camera=new THREE.PerspectiveCamera(45,innerWidth/innerHeight,0.01,100000);
const controls=new OrbitControls(camera,renderer.domElement);
controls.enableDamping=true;

scene.add(new THREE.AmbientLight(0xffffff,0.6));
const k=new THREE.DirectionalLight(0xffffff,1.4); k.position.set(1,2,3); scene.add(k);
const f=new THREE.DirectionalLight(0x9db4ff,0.5); f.position.set(-2,-1,1); scene.add(f);
const r=new THREE.DirectionalLight(0xffffff,0.5); r.position.set(0,2,-3); scene.add(r);

const geo=new STLLoader().parse(buf.buffer);
geo.computeVertexNormals(); geo.center();
const mat=new THREE.MeshStandardMaterial({color:0x9aa6b8,metalness:0.25,roughness:0.55});
const mesh=new THREE.Mesh(geo,mat);
mesh.rotation.x=-Math.PI/2;
scene.add(mesh);

geo.computeBoundingSphere();
const R=geo.boundingSphere.radius;
camera.position.set(R*1.6,R*1.1,R*1.9); controls.target.set(0,0,0); controls.update();
controls.minDistance=R*1.1; controls.maxDistance=R*8;
document.getElementById('load').style.display='none';

let auto=true;
el.addEventListener('pointerdown',()=>auto=false);
function tick(){requestAnimationFrame(tick); if(auto) mesh.rotation.z+=0.004; controls.update(); renderer.render(scene,camera);}
tick();
addEventListener('resize',()=>{camera.aspect=innerWidth/innerHeight;camera.updateProjectionMatrix();renderer.setSize(innerWidth,innerHeight);});
</script>
</body></html>"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("stl")
    ap.add_argument("--out", default=None)
    ap.add_argument("--title", default="Tire 3D")
    ap.add_argument("--subtitle", default="파라메트릭 프린팅/몰드용 모델")
    ap.add_argument("--spec", default="")
    a = ap.parse_args()
    b64 = base64.b64encode(open(a.stl, "rb").read()).decode()
    html = (HTML.replace("__TITLE__", a.title).replace("__SUBTITLE__", a.subtitle)
            .replace("__SPEC__", a.spec or a.title).replace("__STL_B64__", b64))
    out = a.out or (os.path.splitext(a.stl)[0] + "_viewer.html")
    open(out, "w").write(html)
    print("저장:", out, f"({len(html)//1024} KB)")


if __name__ == "__main__":
    main()
