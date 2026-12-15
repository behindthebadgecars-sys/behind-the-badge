// Behind The Badge — 3D test scene: "Is the BMW logo a propeller?" (10 s, 1080x1920)
// Everything is built in code: no AI images, no AI video.
import * as THREE from 'three';
import { EffectComposer } from 'three/addons/postprocessing/EffectComposer.js';
import { RenderPass } from 'three/addons/postprocessing/RenderPass.js';
import { UnrealBloomPass } from 'three/addons/postprocessing/UnrealBloomPass.js';
import { OutputPass } from 'three/addons/postprocessing/OutputPass.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js';

const W = 1080, H = 1920;
let seed = 11;
const rnd = () => { seed = (seed * 16807) % 2147483647; return (seed - 1) / 2147483646; };
const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
const lerp = (a, b, t) => a + (b - a) * t;
const ease = t => 1 - Math.pow(1 - clamp(t), 3);
const easeInOut = t => { t = clamp(t); return t < .5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2; };
const pop = t => { t = clamp(t); const c1 = 1.9, c3 = c1 + 1; return 1 + c3 * Math.pow(t - 1, 3) + c1 * Math.pow(t - 1, 2); };

function canvasTex(w, h, draw, repeat) {
  const c = document.createElement('canvas'); c.width = w; c.height = h;
  draw(c.getContext('2d'), w, h);
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 8;
  if (repeat) { t.wrapS = t.wrapT = THREE.RepeatWrapping; t.repeat.set(...repeat); }
  return t;
}

// ---------- renderer ----------
const renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true });
renderer.setPixelRatio(1); renderer.setSize(W, H);
renderer.toneMapping = THREE.ACESFilmicToneMapping; renderer.toneMappingExposure = 0.88;
renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.PCFSoftShadowMap;
renderer.domElement.style.display = 'none';
document.body.appendChild(renderer.domElement);

const scene = new THREE.Scene();
const pmrem = new THREE.PMREMGenerator(renderer);
scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
scene.fog = new THREE.Fog('#b9d4f3', 140, 760);
const camera = new THREE.PerspectiveCamera(50, W / H, 0.1, 2000);

// ---------- sky ----------
const sunDir = new THREE.Vector3(0.55, 0.38, 0.74).normalize();
const sky = new THREE.Mesh(new THREE.SphereGeometry(900, 48, 24), new THREE.ShaderMaterial({
  side: THREE.BackSide, depthWrite: false, fog: false,
  uniforms: { top: { value: new THREE.Color('#123f96') }, hor: { value: new THREE.Color('#b9d6f7') }, sunDir: { value: sunDir } },
  vertexShader: 'varying vec3 vDir; void main(){ vDir = normalize(position); gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.0); }',
  fragmentShader: `uniform vec3 top; uniform vec3 hor; uniform vec3 sunDir; varying vec3 vDir;
    void main(){ vec3 d = normalize(vDir); float h = clamp(d.y, 0.0, 1.0);
      vec3 c = mix(hor, top, pow(h, 0.5));
      float s = max(dot(d, sunDir), 0.0);
      c += vec3(1.0,0.92,0.75) * (pow(s, 400.0) * 6.0 + pow(s, 12.0) * 0.35);
      gl_FragColor = vec4(c, 1.0); }`
}));
scene.add(sky);

// clouds
const cloudTex = canvasTex(512, 256, (g, w, h) => {
  for (let i = 0; i < 26; i++) {
    const x = w * (0.15 + 0.7 * rnd()), y = h * (0.45 + 0.25 * rnd()), r = 40 + 70 * rnd();
    const gr = g.createRadialGradient(x, y, 0, x, y, r);
    gr.addColorStop(0, 'rgba(255,255,255,0.9)'); gr.addColorStop(1, 'rgba(255,255,255,0)');
    g.fillStyle = gr; g.beginPath(); g.arc(x, y, r, 0, Math.PI * 2); g.fill();
  }
});
for (let i = 0; i < 46; i++) {
  const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: cloudTex, transparent: true, depthWrite: false, opacity: 0.7, fog: false }));
  const a = -Math.PI / 2 + (rnd() - 0.5) * 2.6, d = 300 + 400 * rnd();
  s.position.set(Math.cos(a) * d, 45 + 120 * rnd(), Math.sin(a) * d);
  const sc = 60 + 90 * rnd(); s.scale.set(sc, sc / 2, 1);
  scene.add(s);
}

// ---------- ground + runway ----------
const grassTex = canvasTex(512, 512, (g, w, h) => {
  g.fillStyle = '#4b7535'; g.fillRect(0, 0, w, h);
  for (let i = 0; i < 9000; i++) { g.fillStyle = `hsl(${95 + 25 * rnd()},${35 + 25 * rnd()}%,${22 + 18 * rnd()}%)`; g.fillRect(w * rnd(), h * rnd(), 2, 3); }
}, [220, 220]);
const ground = new THREE.Mesh(new THREE.PlaneGeometry(2400, 2400), new THREE.MeshStandardMaterial({ map: grassTex, roughness: 1 }));
ground.rotation.x = -Math.PI / 2; ground.receiveShadow = true; scene.add(ground);
const runTex = canvasTex(256, 1024, (g, w, h) => {
  g.fillStyle = '#44474d'; g.fillRect(0, 0, w, h);
  for (let i = 0; i < 6000; i++) { const v = 55 + 35 * rnd(); g.fillStyle = `rgb(${v},${v},${v + 4})`; g.fillRect(w * rnd(), h * rnd(), 2, 2); }
  g.fillStyle = '#f2f2f2'; g.fillRect(w / 2 - 5, 0, 10, h * 0.55);
  g.fillRect(10, 0, 6, h); g.fillRect(w - 16, 0, 6, h);
}, [1, 40]);
const runway = new THREE.Mesh(new THREE.PlaneGeometry(16, 900), new THREE.MeshStandardMaterial({ map: runTex, roughness: 0.92 }));
runway.rotation.x = -Math.PI / 2; runway.position.set(0, 0.01, -380); runway.receiveShadow = true; scene.add(runway);

// ---------- lights ----------
const hemi = new THREE.HemisphereLight('#d4e8ff', '#3b5528', 0.7); scene.add(hemi);
const sun = new THREE.DirectionalLight('#fff0d8', 3.0);
sun.position.copy(sunDir).multiplyScalar(30); sun.castShadow = true;
sun.shadow.mapSize.set(2048, 2048);
Object.assign(sun.shadow.camera, { left: -9, right: 9, top: 9, bottom: -9, near: 1, far: 80 });
sun.shadow.bias = -0.0005; scene.add(sun);
const fill = new THREE.DirectionalLight('#b5d2ff', 1.1); fill.position.set(6, 5, 12); scene.add(fill);

// ---------- materials ----------
const M = {
  silver: new THREE.MeshStandardMaterial({ color: '#cfd5dc', metalness: 1, roughness: 0.2 }),
  paint: new THREE.MeshPhysicalMaterial({ color: '#0e2a5e', metalness: 0.35, roughness: 0.28, clearcoat: 1, clearcoatRoughness: 0.04 }),
  dark: new THREE.MeshStandardMaterial({ color: '#2a2d33', metalness: 0.7, roughness: 0.35 }),
  fabric: new THREE.MeshStandardMaterial({ color: '#efe5cf', roughness: 0.7 }),
  wood: new THREE.MeshStandardMaterial({ color: '#7d4f2b', roughness: 0.35, metalness: 0.05, transparent: true }),
  chrome: new THREE.MeshStandardMaterial({ color: '#ffffff', metalness: 1, roughness: 0.06 }),
  tire: new THREE.MeshStandardMaterial({ color: '#161616', roughness: 0.85 }),
  glass: new THREE.MeshStandardMaterial({ color: '#cfe8ff', metalness: 0.2, roughness: 0.05, transparent: true, opacity: 0.35 }),
};
const mesh = (geo, mat, x = 0, y = 0, z = 0) => { const m = new THREE.Mesh(geo, mat); m.position.set(x, y, z); m.castShadow = m.receiveShadow = true; return m; };

// ---------- biplane ----------
const plane = new THREE.Group(); plane.position.y = 1.66; scene.add(plane);
{
  const prof = [[0.04, -4.3], [0.22, -3.9], [0.42, -2.6], [0.66, -0.9], [0.8, 0.6], [0.84, 1.6], [0.84, 1.95], [0, 1.95]].map(([r, y]) => new THREE.Vector2(r, y));
  const fus = mesh(new THREE.LatheGeometry(prof, 64), M.paint); fus.rotation.x = Math.PI / 2; plane.add(fus);
  const cowl = mesh(new THREE.CylinderGeometry(0.9, 0.86, 0.6, 64, 1, true), M.silver, 0, 0, 2.15); cowl.rotation.x = Math.PI / 2; cowl.material = M.silver.clone(); cowl.material.side = THREE.DoubleSide; plane.add(cowl);
  plane.add(mesh(new THREE.TorusGeometry(0.89, 0.05, 16, 96), M.chrome, 0, 0, 2.45));
  plane.add(mesh(new THREE.CircleGeometry(0.86, 64), M.dark, 0, 0, 1.9));
  for (let i = 0; i < 9; i++) { const a = i / 9 * Math.PI * 2, c = mesh(new THREE.CylinderGeometry(0.1, 0.12, 0.62, 16), M.dark, Math.cos(a) * 0.5, Math.sin(a) * 0.5, 2.12); c.rotation.z = a - Math.PI / 2; plane.add(c); }
  for (let i = 0; i < 7; i++) { // radial engine cylinders
    const a = i / 7 * Math.PI * 2, c = mesh(new THREE.CylinderGeometry(0.11, 0.13, 0.42, 16), M.dark, Math.cos(a) * 0.95, Math.sin(a) * 0.95, 2.05);
    c.rotation.z = a - Math.PI / 2; plane.add(c);
  }
  const spin = mesh(new THREE.ConeGeometry(0.27, 0.6, 48), M.chrome, 0, 0, 2.78); spin.rotation.x = Math.PI / 2; plane.add(spin);
  plane.add(mesh(new RoundedBoxGeometry(9.2, 0.13, 1.55, 4, 0.06), M.fabric, 0, 1.95, 0.85));
  plane.add(mesh(new RoundedBoxGeometry(8.2, 0.13, 1.45, 4, 0.06), M.fabric, 0, -0.42, 0.85));
  for (const x of [-3.3, -1.2, 1.2, 3.3]) for (const z of [0.35, 1.35]) plane.add(mesh(new THREE.CylinderGeometry(0.035, 0.035, 2.3, 8), M.dark, x, 0.76, z));
  plane.add(mesh(new RoundedBoxGeometry(3.2, 0.08, 0.95, 3, 0.03), M.fabric, 0, 0.12, -3.75));
  plane.add(mesh(new RoundedBoxGeometry(0.08, 1.15, 1.0, 3, 0.03), M.fabric, 0, 0.62, -3.85));
  const ws = mesh(new THREE.BoxGeometry(0.75, 0.36, 0.02), M.glass, 0, 0.98, 0.25); ws.rotation.x = -0.35; plane.add(ws);
  for (const x of [-0.9, 0.9]) {
    const strut = mesh(new THREE.CylinderGeometry(0.05, 0.05, 1.25, 8), M.dark, x * 0.75, -0.75, 1.3); strut.rotation.z = x > 0 ? 0.35 : -0.35; plane.add(strut);
    const tire = mesh(new THREE.TorusGeometry(0.4, 0.15, 20, 48), M.tire, x, -1.12, 1.3); tire.rotation.y = Math.PI / 2; plane.add(tire);
    const hub = mesh(new THREE.CylinderGeometry(0.3, 0.3, 0.2, 32), M.silver, x, -1.12, 1.3); hub.rotation.z = Math.PI / 2; plane.add(hub);
  }
}
const prop = new THREE.Group(); prop.position.set(0, 0, 2.55); plane.add(prop);
for (const s of [1, -1]) {
  const b = mesh(new THREE.SphereGeometry(1, 32, 16), M.wood, 0, 0.8 * s, 0);
  b.scale.set(0.15, 0.8, 0.045); b.rotation.y = 0.35 * s; prop.add(b);
}
prop.add(mesh(new THREE.CylinderGeometry(0.2, 0.2, 0.16, 32), M.chrome).rotateX(Math.PI / 2));
// spinning-prop blur disc: two blades blurring against a blue sky read as blue + white quarters
const blurTex = canvasTex(1024, 1024, (g, w, h) => {
  const cx = w / 2, cy = h / 2, R = w / 2 - 4;
  for (let i = 0; i < 720; i++) {
    const a0 = i / 720 * Math.PI * 2, a1 = (i + 1.5) / 720 * Math.PI * 2;
    const q = Math.cos(2 * a0); const k = (q + 1) / 2;            // smooth 4-sector blend
    const col = [lerp(28, 255, k), lerp(105, 255, k), lerp(212, 255, k)];
    const gr = g.createRadialGradient(cx, cy, 0, cx, cy, R);
    gr.addColorStop(0, `rgba(${col},0.85)`); gr.addColorStop(0.86, `rgba(${col},0.7)`); gr.addColorStop(1, `rgba(${col},0)`);
    g.fillStyle = gr; g.beginPath(); g.moveTo(cx, cy); g.arc(cx, cy, R, a0, a1); g.closePath(); g.fill();
  }
});
const blurMat = new THREE.MeshBasicMaterial({ map: blurTex, transparent: true, depthWrite: false, opacity: 0 });
const blurDisc = new THREE.Mesh(new THREE.CircleGeometry(1.62, 96), blurMat); blurDisc.position.set(0, 0, 2.6); plane.add(blurDisc);

// ---------- badge set (far away, its own little studio) ----------
const BADGE = new THREE.Vector3(260, 60, 0);
const studio = new THREE.Group(); studio.position.copy(BADGE); scene.add(studio);
studio.add(new THREE.Mesh(new THREE.PlaneGeometry(120, 200), new THREE.MeshBasicMaterial({ color: '#06101f', fog: false })).translateZ(-14));
const roundelTex = canvasTex(1024, 1024, (g, w) => {
  const c = w / 2; const cols = ['#ffffff', '#1c69d4', '#ffffff', '#1c69d4']; // TL white, TR blue, BR white, BL blue
  cols.forEach((col, i) => { g.fillStyle = col; g.beginPath(); g.moveTo(c, c); g.arc(c, c, c, Math.PI + i * Math.PI / 2, Math.PI + (i + 1) * Math.PI / 2); g.fill(); });
});
const badge = new THREE.Group(); studio.add(badge);
{
  const ring = mesh(new THREE.CylinderGeometry(1.5, 1.5, 0.26, 128), new THREE.MeshStandardMaterial({ color: '#08090b', metalness: 0.3, roughness: 0.3 }));
  ring.rotation.x = Math.PI / 2; badge.add(ring);
  badge.add(mesh(new THREE.TorusGeometry(1.5, 0.075, 24, 160), M.chrome, 0, 0, 0.1));
  badge.add(mesh(new THREE.TorusGeometry(0.98, 0.055, 24, 160), M.chrome, 0, 0, 0.14));
  badge.add(mesh(new THREE.CircleGeometry(0.96, 128), new THREE.MeshStandardMaterial({ map: roundelTex, roughness: 0.22, metalness: 0.15 }), 0, 0, 0.135));
}
const flagTex = canvasTex(1600, 1100, (g, w, h) => {  // Bavarian lozenges (diamonds)
  g.fillStyle = '#ffffff'; g.fillRect(0, 0, w, h);
  const s = 170, v = 110; g.fillStyle = '#2b8ed6';
  for (let j = -1; j < h / v * 2 + 2; j++) for (let i = -1; i < w / s + 2; i++) {
    if (((j % 2) + 2) % 2) continue;                       // blue on even rows; odd rows = the white diamonds between
    const cx = i * s, cy = j * v / 2;
    g.beginPath(); g.moveTo(cx, cy - v / 2); g.lineTo(cx + s / 2, cy); g.lineTo(cx, cy + v / 2); g.lineTo(cx - s / 2, cy); g.closePath(); g.fill();
  }
});
const flagGeo = new THREE.PlaneGeometry(13, 11, 80, 60); flagGeo.translate(6.5, 0, 0);
const flagBase = flagGeo.attributes.position.array.slice();
const flag = mesh(flagGeo, new THREE.MeshStandardMaterial({ map: flagTex, roughness: 0.85, side: THREE.DoubleSide }), -6.5, 0.2, -4.5);
studio.add(flag);
const key2 = new THREE.SpotLight('#ffffff', 260, 40, 0.6, 0.5, 2); key2.position.set(BADGE.x + 3, BADGE.y + 6, BADGE.z + 9);
key2.target.position.copy(BADGE); scene.add(key2, key2.target);
const rim2 = new THREE.PointLight('#7fb4ff', 60, 20, 2); rim2.position.set(BADGE.x - 4, BADGE.y + 3, BADGE.z - 2); scene.add(rim2);
// floating sparks
const sparkTex = canvasTex(64, 64, (g) => { const gr = g.createRadialGradient(32, 32, 0, 32, 32, 32); gr.addColorStop(0, 'rgba(255,255,255,1)'); gr.addColorStop(1, 'rgba(255,255,255,0)'); g.fillStyle = gr; g.fillRect(0, 0, 64, 64); });
const NS = 260, sparkBase = new Float32Array(NS * 3);
for (let i = 0; i < NS; i++) sparkBase.set([(rnd() - .5) * 14, (rnd() - .5) * 22, -2 - 9 * rnd()], i * 3);
const sparkGeo = new THREE.BufferGeometry(); sparkGeo.setAttribute('position', new THREE.BufferAttribute(sparkBase.slice(), 3));
const sparks = new THREE.Points(sparkGeo, new THREE.PointsMaterial({ map: sparkTex, size: 0.09, color: '#9cc8ff', transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, fog: false }));
studio.add(sparks);

// ---------- post ----------
const composer = new EffectComposer(renderer); composer.setPixelRatio(1); composer.setSize(W, H);
composer.addPass(new RenderPass(scene, camera));
const bloom = new UnrealBloomPass(new THREE.Vector2(W, H), 0.2, 0.5, 0.93); composer.addPass(bloom);
composer.addPass(new OutputPass());

// ---------- timeline ----------
const T_DECEL = 3.0, T_STOP = 3.85, T_WRONG = 3.95, T_CUT = 4.9;
const revs = t => t < T_DECEL ? 24 : t < T_STOP ? 24 * Math.pow(1 - (t - T_DECEL) / (T_STOP - T_DECEL), 2.4) : 0;
function propAngle(t) { let a = 0; const dt = 1 / 600; for (let x = 0; x < t; x += dt) a += revs(x) * 2 * Math.PI * dt; return a; }
const stopRaw = propAngle(T_STOP + 0.01); const stopOffset = 0.18 - (stopRaw % (Math.PI * 2));
const shake = (t, t0, amt) => { const k = t - t0; if (k < 0 || k > 0.5) return [0, 0]; const d = amt * Math.pow(1 - k / 0.5, 2); return [Math.sin(k * 97) * d, Math.cos(k * 83) * d]; };

function update(t) {
  const inStudio = t >= T_CUT;
  key2.visible = rim2.visible = inStudio; sun.castShadow = !inStudio;
  prop.rotation.z = propAngle(t) + stopOffset;
  const blur = clamp((revs(t) - 2.5) / 9);
  M.wood.opacity = 1 - 0.9 * blur; blurMat.opacity = 0.92 * blur; blurDisc.rotation.z = -t * 0.7;

  if (!inStudio) {
    let pos, look;
    if (t < T_DECEL) { const u = t / T_DECEL; pos = [lerp(3.6, 1.7, easeInOut(u)), lerp(0.75, 1.0, u), lerp(11.5, 7.6, easeInOut(u))]; look = [0.15, 2.05, 2.4]; }
    else { const u = (t - T_DECEL) / (T_CUT - T_DECEL); pos = [lerp(0.6, 0.2, ease(u)), 1.8, lerp(10.4, 9.2, ease(u))]; look = [0, 1.55, 2.5]; }
    const [sx, sy] = shake(t, T_WRONG, 0.06);
    camera.position.set(pos[0] + sx, pos[1] + sy, pos[2]); camera.lookAt(look[0] + sx, look[1] + sy, look[2]);
  } else {
    const u = (t - T_CUT) / (10 - T_CUT);
    const fly = ease((t - T_CUT) / 0.75);
    badge.position.set(0, 0, lerp(9, 0, fly)); badge.rotation.set(0, lerp(Math.PI * 4, 0, fly) + Math.sin(t * 1.3) * 0.12 * fly, 0);
    const unfurl = easeInOut((t - 5.45) / 0.9);
    flag.scale.set(Math.max(0.001, unfurl), 1, 1);
    const p = flagGeo.attributes.position.array;
    for (let i = 0; i < p.length; i += 3) { const x = flagBase[i], y = flagBase[i + 1]; p[i + 2] = flagBase[i + 2] + Math.sin(x * 0.9 - t * 3.2 + y * 0.25) * 0.32 * (x / 13) + Math.sin(x * 2.1 - t * 5) * 0.05; }
    flagGeo.attributes.position.needsUpdate = true; flagGeo.computeVertexNormals();
    const sp = sparkGeo.attributes.position.array; for (let i = 0; i < NS; i++) sp[i * 3 + 1] = ((sparkBase[i * 3 + 1] + t * 0.6 + 11) % 22) - 11;
    sparkGeo.attributes.position.needsUpdate = true;
    const [sx, sy] = shake(t, T_CUT + 0.72, 0.05);
    camera.position.set(BADGE.x + lerp(0.6, -0.4, u) + sx, BADGE.y + lerp(0.25, 0.45, u) + sy, BADGE.z + lerp(8.2, 6.6, easeInOut(u)));
    camera.lookAt(BADGE.x + sx, BADGE.y + 0.95 + sy, BADGE.z);
  }
}

// ---------- 2D overlay (text, stamp, grade) ----------
const out = document.createElement('canvas'); out.width = W; out.height = H; const g = out.getContext('2d');
function rrect(x, y, w, h, r) { g.beginPath(); g.moveTo(x + r, y); g.arcTo(x + w, y, x + w, y + h, r); g.arcTo(x + w, y + h, x, y + h, r); g.arcTo(x, y + h, x, y, r); g.arcTo(x, y, x + w, y, r); g.closePath(); }
function label(s, y, size, color, sc = 1, a = 1) {
  if (sc <= 0.01 || a <= 0.01) return;
  g.save(); g.font = `700 ${size}px Poppins`; const fit = Math.min(1, (W - 110) / g.measureText(s).width);
  g.globalAlpha = a; g.translate(W / 2, y); g.scale(sc * fit, sc * fit); g.textAlign = 'center'; g.textBaseline = 'middle'; g.lineJoin = 'round';
  g.shadowColor = 'rgba(0,0,0,0.5)'; g.shadowBlur = 30; g.shadowOffsetY = 8;
  g.lineWidth = size * 0.17; g.strokeStyle = 'rgba(8,12,24,0.9)'; g.strokeText(s, 0, 0);
  g.shadowColor = 'transparent'; g.fillStyle = color; g.fillText(s, 0, 0); g.restore();
}
function pill(s, y, size, bg, sc = 1) {
  if (sc <= 0.01) return;
  g.save(); g.font = `700 ${size}px Poppins`; const w = g.measureText(s).width + size * 1.4, h = size * 1.75;
  g.translate(W / 2, y); g.scale(sc, sc); g.shadowColor = 'rgba(0,0,0,0.4)'; g.shadowBlur = 24; g.fillStyle = bg; rrect(-w / 2, -h / 2, w, h, h / 2); g.fill();
  g.shadowColor = 'transparent'; g.fillStyle = '#fff'; g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText(s, 0, size * 0.06); g.restore();
}
function stamp(s, t0, t, cx, cy) {
  const k = t - t0; if (k < 0) return;
  const sc = lerp(2.8, 1, ease(k / 0.16)), a = clamp(k / 0.05);
  g.save(); g.globalAlpha = 0.28 * a; g.fillStyle = '#000'; g.fillRect(0, 0, W, H); g.restore();
  g.save(); g.globalAlpha = a; g.translate(cx, cy); g.rotate(-0.16); g.scale(sc, sc);
  g.font = '700 190px Poppins'; const w = g.measureText(s).width;
  g.shadowColor = 'rgba(0,0,0,0.5)'; g.shadowBlur = 30; g.strokeStyle = '#ff2d2d'; g.lineWidth = 20; rrect(-w / 2 - 44, -135, w + 88, 260, 34); g.stroke();
  g.fillStyle = '#ff2d2d'; g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText(s, 0, 10); g.restore();
}
const vign = g.createRadialGradient(W / 2, H * 0.48, H * 0.25, W / 2, H * 0.5, H * 0.72);
vign.addColorStop(0, 'rgba(0,0,0,0)'); vign.addColorStop(1, 'rgba(0,0,0,0.55)');
const topShade = g.createLinearGradient(0, 0, 0, 640); topShade.addColorStop(0, 'rgba(0,10,30,0.55)'); topShade.addColorStop(1, 'rgba(0,10,30,0)');

function overlay(t) {
  g.fillStyle = vign; g.fillRect(0, 0, W, H);
  g.fillStyle = topShade; g.fillRect(0, 0, W, 640);
  g.save(); g.font = '700 30px Poppins'; g.fillStyle = 'rgba(255,255,255,0.75)'; g.textAlign = 'center'; g.fillText('BEHIND THE BADGE', W / 2, 92); g.restore();
  if (t < T_CUT) {
    const br = 1 + 0.025 * Math.sin(t * 5);
    label('THE BMW LOGO', 300, 112, '#ffffff', br);
    label('IS A PROPELLER?', 430, 112, '#ffb020', br);
    stamp('WRONG', T_WRONG, t, W / 2, 1380);
  } else {
    const k = t - T_CUT;
    g.save(); g.globalAlpha = clamp(1 - k / 0.25); g.fillStyle = '#fff'; g.fillRect(0, 0, W, H); g.restore();
    label("IT'S THE FLAG", 300, 112, '#ffffff', pop((t - 5.9) / 0.35));
    label('OF BAVARIA', 430, 112, '#5fb4ff', pop((t - 6.05) / 0.35));
    label('BMW = Bayerische Motoren Werke', 1540, 52, '#ffffff', pop((t - 7.1) / 0.35));
    pill('SEND THIS TO A CAR FRIEND', 1700, 48, '#ff7a1a', pop((t - 8.2) / 0.35));
  }
}

window.renderAt = (t) => { update(t); composer.render(); g.clearRect(0, 0, W, H); g.drawImage(renderer.domElement, 0, 0); overlay(t); return out.toDataURL('image/jpeg', 0.93); };
const font = new FontFace('Poppins', 'url(/fonts/Poppins-Bold.ttf)', { weight: '700' });
font.load().then(f => { document.fonts.add(f); window.READY = true; });
