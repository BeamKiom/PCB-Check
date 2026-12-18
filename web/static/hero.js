// ตัวอย่างหน้าแรก (spike ทิ้งได้): บอร์ด motor จริงของผู้ใช้เป็นโมเดล 3D ลอยเอียง แสงอ่อนจากด้านล่าง
import * as THREE from './vendor/three.module.js';

const data = await (await fetch('board.json')).json();
const [x0, y0, x1, y1] = data.bounds;
const BW = x1 - x0, BH = y1 - y0, CX = (x0 + x1) / 2, CY = (y0 + y1) / 2, T = 1.6;
const at = (gx, gy) => [gx - CX, -(gy - CY)];
const STUDENT_ID = 'B6729288', ID_BOX = [141.5, -119.5, 165, -115], ID_BOX_H = 3.8;
// แยกพื้นทองแดงเทเต็ม (GND pour) ออกจากลายเส้น: กรอบใหญ่เกิน 15% ของบอร์ด
for (const k of data.copper) {
  const n = k.path.match(/-?\d+(\.\d+)?/g).map(Number), xs = n.filter((_, i) => i % 2 === 0), ys = n.filter((_, i) => i % 2);
  k.pour = !k.pad && (Math.max(...xs) - Math.min(...xs)) * (Math.max(...ys) - Math.min(...ys)) > 0.012 * BW * BH;
  // ตัวอักษรทองแดงรหัสนักศึกษาเดิมบนบอร์ด (ด้านล่าง กลับด้าน): ซ่อนแล้ววาดรหัสใหม่แทน
  k.idText = !k.pad && Math.min(...xs) > ID_BOX[0] && Math.max(...xs) < ID_BOX[2] && Math.min(...ys) > ID_BOX[1] && Math.max(...ys) < ID_BOX[3];
}
data.copper = data.copper.filter(k => !k.idText);
function drawId(ctx, s, color) {   // พิกัดพิกเซลของ canvas ไม่กลับแกน
  ctx.save(); ctx.setTransform(1, 0, 0, 1, 0, 0);
  ctx.fillStyle = color; ctx.textBaseline = 'alphabetic';
  ctx.font = `600 ${ID_BOX_H * 1.32 * s}px Plex, sans-serif`;
  const w = ID_BOX[2] - ID_BOX[0], fit = Math.min(1, w * s / ctx.measureText(STUDENT_ID).width);
  ctx.translate((ID_BOX[0] - x0) * s, (y1 - ID_BOX[1]) * s); ctx.scale(fit, 1);
  ctx.fillText(STUDENT_ID, 0, 0);
  ctx.restore();
}   // พิกัด Gerber (มม., y ขึ้น) → ฉาก (x ขวา, z เข้าหากล้อง)

/* ---------- ผิวบอร์ด: วาดจากลายทองแดงจริงลง canvas ---------- */
function surface(width) {
  const c = document.createElement('canvas');
  c.width = width; c.height = Math.round(width * BH / BW);
  const ctx = c.getContext('2d'), s = width / BW;
  const toBoard = () => ctx.setTransform(s, 0, 0, -s, -x0 * s, y1 * s);
  return { c, ctx, s, toBoard };
}

const base = surface(2048);
{
  const { ctx, c, toBoard } = base;
  const g = ctx.createLinearGradient(0, 0, c.width, c.height);
  g.addColorStop(0, '#0d3b2c'); g.addColorStop(1, '#082a20');
  ctx.fillStyle = g; ctx.fillRect(0, 0, c.width, c.height);
  for (let i = 0; i < 9000; i++) {   // ผิว solder mask ไม่เรียบสนิท
    ctx.fillStyle = `rgba(255,255,255,${Math.random() * 0.025})`;
    ctx.fillRect(Math.random() * c.width, Math.random() * c.height, 2, 2);
  }
  toBoard();
  for (const k of data.copper.filter(k => k.pour)) { ctx.fillStyle = '#0f4634'; ctx.fill(new Path2D(k.path)); }
  for (const k of data.copper.filter(k => !k.pad && !k.pour)) { ctx.fillStyle = '#2b9466'; ctx.fill(new Path2D(k.path)); }
  drawId(ctx, base.s, '#2b9466');
  for (const k of data.copper.filter(k => k.pad)) { ctx.fillStyle = '#e0b860'; ctx.fill(new Path2D(k.path)); }
  ctx.fillStyle = '#05110c'; ctx.fill(new Path2D(data.holes));
  // silkscreen: กรอบอุปกรณ์และชื่อ
  ctx.strokeStyle = 'rgba(240,244,238,.85)'; ctx.lineWidth = 0.22;
  for (const p of data.parts) {
    const w = Math.max(p.w, 2) + 4, h = Math.max(p.h, 2) + 4;
    ctx.strokeRect(p.cx - w / 2, p.cy - h / 2, w, h);
  }
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  ctx.fillStyle = 'rgba(240,244,238,.9)'; ctx.font = `600 ${Math.round(base.s * 2.6)}px Plex, sans-serif`;
  for (const p of data.parts) {
    const h = Math.max(p.h, 2) + 4;
    ctx.fillText(p.ref, (p.cx - x0 - Math.max(p.w, 2) / 2 - 2) * base.s, (y1 - p.cy + h / 2 + 3.2) * base.s);
  }
  ctx.font = `600 ${Math.round(base.s * 3.2)}px Plex, sans-serif`;
  ctx.fillText('PWM MOTOR DRIVER · ENG SUT', 4 * base.s, (BH - 3.5) * base.s);
}

// แสงวิ่งตามลายทองแดง: หน้ากากลาย + แถบแสงเลื่อน
const glow = surface(1024), mask = surface(1024);
mask.toBoard();
mask.ctx.fillStyle = '#fff';
for (const k of data.copper.filter(k => !k.pour)) mask.ctx.fill(new Path2D(k.path));
drawId(mask.ctx, mask.s, '#fff');

const mapTex = new THREE.CanvasTexture(base.c);
mapTex.colorSpace = THREE.SRGBColorSpace; mapTex.anisotropy = 8;
const glowTex = new THREE.CanvasTexture(glow.c);

function paintGlow(t) {
  const { ctx, c } = glow;
  ctx.globalCompositeOperation = 'source-over';
  ctx.clearRect(0, 0, c.width, c.height);
  ctx.fillStyle = 'rgba(40,200,255,.10)'; ctx.fillRect(0, 0, c.width, c.height);
  for (const [speed, width, shift] of [[0.16, 170, 0], [0.11, 110, 0.55]]) {
    const p = ((t * speed + shift) % 1.4 - 0.2) * c.width;
    const g = ctx.createLinearGradient(p - width, 0, p + width, c.height * 0.25);
    g.addColorStop(0, 'rgba(60,240,200,0)'); g.addColorStop(0.5, 'rgba(110,255,220,.8)'); g.addColorStop(1, 'rgba(60,240,200,0)');
    ctx.fillStyle = g; ctx.fillRect(0, 0, c.width, c.height);
  }
  ctx.globalCompositeOperation = 'destination-in';
  ctx.drawImage(mask.c, 0, 0);
  glowTex.needsUpdate = true;
}

/* ---------- ฉาก ---------- */
const canvas = document.getElementById('board');
const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });
renderer.setPixelRatio(Math.min(devicePixelRatio, 1.75));
renderer.toneMapping = THREE.ACESFilmicToneMapping; renderer.toneMappingExposure = 1.15;
renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.PCFSoftShadowMap;

const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(30, 1, 1, 2000);
camera.position.set(0, 150, 235); camera.lookAt(0, -6, 0);

const pcb = new THREE.Group();
scene.add(pcb);

const std = (color, rough = 0.55, metal = 0, extra = {}) => new THREE.MeshStandardMaterial({ color, roughness: rough, metalness: metal, ...extra });
const edge = std(0xb7a774, 0.8);
const top = new THREE.MeshStandardMaterial({ map: mapTex, roughness: 0.42, metalness: 0.15, emissive: 0xffffff, emissiveMap: glowTex, emissiveIntensity: 0.95 });
const board = new THREE.Mesh(new THREE.BoxGeometry(BW, T, BH), [edge, edge, top, std(0x07241a, 0.7), edge, edge]);
board.position.y = T / 2; board.receiveShadow = true; board.castShadow = true;
pcb.add(board);

function add(geo, mat, x, y, z, setup) {
  const m = new THREE.Mesh(geo, mat);
  m.position.set(x, y + T, z); m.castShadow = true; m.receiveShadow = true;
  if (setup) setup(m);
  pcb.add(m);
  return m;
}

function label(text, w, h, bg = null, fg = '#e9eef5') {
  const c = document.createElement('canvas'); c.width = 512; c.height = Math.round(512 * h / w);
  const ctx = c.getContext('2d');
  if (bg) { ctx.fillStyle = bg; ctx.fillRect(0, 0, c.width, c.height); }
  ctx.fillStyle = fg; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
  let size = c.height * 0.42; ctx.font = `600 ${size}px Plex, sans-serif`;
  while (ctx.measureText(text).width > c.width * 0.86) { size *= 0.9; ctx.font = `600 ${size}px Plex, sans-serif`; }
  ctx.fillText(text, c.width / 2, c.height / 2);
  const tex = new THREE.CanvasTexture(c); tex.colorSpace = THREE.SRGBColorSpace; tex.anisotropy = 8;
  return new THREE.MeshBasicMaterial({ map: tex, transparent: true, toneMapped: false });
}
const topLabel = (text, w, d, x, y, z, rotY = 0) =>
  add(new THREE.PlaneGeometry(w, d), label(text, w, d), x, y + 0.02, z, m => { m.rotation.set(-Math.PI / 2, 0, rotY); m.castShadow = false; });

const leadMat = std(0xd9dde3, 0.25, 0.9);
function leads(x, z, along, length, height) {   // ขาโลหะ: งอลงสองข้างของตัวยาว
  const [dx, dz] = along === 'x' ? [length / 2, 0] : [0, length / 2];
  for (const s of [-1, 1]) add(new THREE.CylinderGeometry(0.3, 0.3, height, 8), leadMat, x + s * dx, height / 2, z + s * dz);
  add(new THREE.CylinderGeometry(0.3, 0.3, length, 8), leadMat, x, height, z, m => (along === 'x' ? m.rotation.z = Math.PI / 2 : m.rotation.x = Math.PI / 2));
}
function axial(x, z, along, len, r, mat, h) {
  return add(new THREE.CylinderGeometry(r, r, len, 28), mat, x, h, z, m => (along === 'x' ? m.rotation.z = Math.PI / 2 : m.rotation.x = Math.PI / 2));
}
function bands(x, z, along, r, h, colors, start, step) {
  colors.forEach((c, i) => {
    const o = start + i * step, [bx, bz] = along === 'x' ? [x + o, z] : [x, z + o];
    axial(bx, bz, along, 0.75, r + 0.06, std(c, 0.5), h);
  });
}

const resistorBands = { R1: [0xffff00, 0x8b00ff, 0xff0000], R2: [0x7a3b12, 0x000000, 0x7a3b12], R3: [0x7a3b12, 0x000000, 0xff8c00] };
for (const p of data.parts) {
  const [x, z] = at(p.cx, p.cy);
  const along = p.w >= p.h ? 'x' : 'z', span = Math.max(p.w, p.h);
  const ref = p.ref;
  if (ref.startsWith('R') && !ref.startsWith('RV')) {
    leads(x, z, along, span, 2.6);
    axial(x, z, along, 10, 1.9, std(0xd9c49b, 0.6), 2.6);
    bands(x, z, along, 1.9, 2.6, [...(resistorBands[ref] || [0x7a3b12, 0, 0xff0000]), 0xc9a43a], -3.2, 1.8);
  } else if (/^D[12]$/.test(ref)) {
    leads(x, z, along, span, 1.6);
    axial(x, z, along, 4, 0.95, std(0xff8a3d, 0.15, 0, { transparent: true, opacity: 0.85, emissive: 0x401400 }), 1.6);
    bands(x, z, along, 0.95, 1.6, [0x111111], 1.4, 0);
  } else if (ref === 'D3') {
    leads(x, z, along, span, 3.2);
    axial(x, z, along, 9.5, 2.7, std(0x161616, 0.45), 3.2);
    bands(x, z, along, 2.7, 3.2, [0xcfd4da], 3.6, 0);
  } else if (ref.startsWith('C')) {
    for (const s of [-1, 1]) add(new THREE.CylinderGeometry(0.3, 0.3, 3, 8), leadMat, x + (along === 'x' ? s * 2.5 : 0), 1.5, z + (along === 'z' ? s * 2.5 : 0));
    add(new THREE.CylinderGeometry(5.2, 5.2, 2.6, 40), std(ref === 'C1' ? 0xc4662a : 0x2a5fb3, 0.5), x, 8, z, m => (along === 'z' ? m.rotation.z = Math.PI / 2 : m.rotation.x = Math.PI / 2));
  } else if (ref.startsWith('K')) {
    add(new THREE.BoxGeometry(19.2, 15.4, 15.5), std(0x1d5fd0, 0.35, 0.05), x, 7.7, z);
    topLabel('SRD-05VDC-SL-C', 16, 6, x, 15.4, z);
  } else if (ref === 'U1') {
    const long = (Math.round(p.rot) % 180 === 0) ? 'z' : 'x';
    const [bw, bd] = long === 'z' ? [6.4, 9.8] : [9.8, 6.4];
    add(new THREE.BoxGeometry(bw, 3.3, bd), std(0x141414, 0.5), x, 2.3, z);
    for (let i = 0; i < 4; i++) for (const s of [-1, 1]) {
      const o = -3.81 + i * 2.54;
      const [px, pz] = long === 'z' ? [x + s * 3.6, z + o] : [x + o, z + s * 3.6];
      add(new THREE.BoxGeometry(long === 'z' ? 1.2 : 0.5, 3, long === 'z' ? 0.5 : 1.2), leadMat, px, 1.5, pz);
    }
    topLabel('NE555P', long === 'z' ? 9 : 9, 4.5, x, 3.95, z, long === 'z' ? Math.PI / 2 : 0);
  } else if (ref === 'Q1') {
    add(new THREE.BoxGeometry(10, 9, 4.5), std(0x141414, 0.45), x, 7, z);
    add(new THREE.BoxGeometry(10, 7, 1.3), std(0xc8ccd2, 0.25, 0.95), x, 14.5, z - 1.6);
    add(new THREE.PlaneGeometry(8.5, 3.6), label('IRF740', 8.5, 3.6), x, 7.5, z + 2.27);
    for (const s of [-1, 0, 1]) add(new THREE.BoxGeometry(0.8, 2.5, 0.5), leadMat, x + s * 2.54, 1.25, z);
  } else if (ref.startsWith('J')) {
    add(new THREE.BoxGeometry(8, 10, 10.2), std(0x1a8a4a, 0.5), x, 5, z);
    for (const s of [-1, 1]) add(new THREE.CylinderGeometry(1.6, 1.6, 0.8, 24), std(0xd5d9de, 0.3, 0.9), x, 10.3, z + s * 2.5);
  } else if (ref.startsWith('SW')) {
    add(new THREE.BoxGeometry(12, 6, 6.5), std(0x2b2f36, 0.45), x, 3, z);
    add(new THREE.BoxGeometry(2.6, 4, 2.6), std(0xf2f2f2, 0.4), x + 2, 7, z);
  } else if (ref.startsWith('RV')) {
    add(new THREE.BoxGeometry(9.5, 6, 9.5), std(0x2457c5, 0.4), x, 3, z);
    add(new THREE.CylinderGeometry(2.4, 2.4, 3.5, 32), std(0xf1f1f1, 0.5), x, 7.6, z);
  } else {
    add(new THREE.BoxGeometry(Math.max(p.w, 4) + 2, 4, Math.max(p.h, 4) + 2), std(0x333333), x, 2, z);
  }
}

/* ---------- แสง ---------- */
scene.add(new THREE.HemisphereLight(0x7f95cf, 0x062a34, 0.7));
const key = new THREE.DirectionalLight(0xffffff, 2.2);
key.position.set(-80, 160, 90); key.castShadow = true;
key.shadow.mapSize.set(2048, 2048);
Object.assign(key.shadow.camera, { left: -90, right: 90, top: 90, bottom: -90, near: 10, far: 400 });
key.shadow.bias = -0.0005; key.shadow.radius = 4;
scene.add(key);
const rim = new THREE.DirectionalLight(0x29c6ff, 1.6); rim.position.set(60, -40, -120); scene.add(rim);
const under = new THREE.PointLight(0x2fd6ff, 3.2, 260, 0); under.position.set(0, -38, 10); scene.add(under);

// แอ่งแสงใต้บอร์ด
function radial(inner, outer) {
  const c = document.createElement('canvas'); c.width = c.height = 256;
  const ctx = c.getContext('2d'), g = ctx.createRadialGradient(128, 128, 0, 128, 128, 128);
  g.addColorStop(0, inner); g.addColorStop(0.45, outer); g.addColorStop(1, 'rgba(0,0,0,0)');
  ctx.fillStyle = g; ctx.fillRect(0, 0, 256, 256);
  return new THREE.CanvasTexture(c);
}
const addLight = { transparent: true, depthWrite: false, toneMapped: false, blending: THREE.CustomBlending,
  blendEquation: THREE.AddEquation, blendSrc: THREE.SrcAlphaFactor, blendDst: THREE.OneFactor,
  blendSrcAlpha: THREE.ZeroFactor, blendDstAlpha: THREE.OneFactor };
const pool = new THREE.Mesh(new THREE.PlaneGeometry(300, 210), new THREE.MeshBasicMaterial({
  map: radial('rgba(60,215,255,.75)', 'rgba(20,110,220,.22)'), ...addLight }));
pool.rotation.x = -Math.PI / 2; pool.position.y = -34;
scene.add(pool);

// ฝุ่นแสงลอยขึ้นช้า ๆ
const N = 170, dust = new Float32Array(N * 3);
for (let i = 0; i < N; i++) dust.set([(Math.random() - 0.5) * 260, -40 + Math.random() * 110, (Math.random() - 0.5) * 160], i * 3);
const dustGeo = new THREE.BufferGeometry(); dustGeo.setAttribute('position', new THREE.BufferAttribute(dust, 3));
scene.add(new THREE.Points(dustGeo, new THREE.PointsMaterial({ color: 0x7fe7ff, size: 1.3, opacity: 0.6, ...addLight })));

/* ---------- ขยับ ---------- */
const still = matchMedia('(prefers-reduced-motion: reduce)').matches && new URLSearchParams(location.search).get('motion') !== 'on';
const mouse = { x: 0, y: 0, tx: 0, ty: 0 };
addEventListener('pointermove', e => { mouse.tx = e.clientX / innerWidth - 0.5; mouse.ty = e.clientY / innerHeight - 0.5; });

// canvas เต็มจอหลังข้อความ (ไม่มีขอบ canvas ให้เห็นรอยต่อ) แล้วเลื่อนภาพให้บอร์ดอยู่ฝั่งขวา / ด้านบนบนจอแคบ
function fit() {
  const w = innerWidth, h = innerHeight, narrow = w < 880;
  renderer.setSize(w, h, false); camera.aspect = w / h;
  camera.position.set(0, 118, 185).multiplyScalar(narrow ? 1.7 : 1.28 * Math.max(1, 1.6 / (w / h)) * Math.sqrt(Math.max(1, 1500 / w)));
  camera.lookAt(0, -6, 0);
  camera.setViewOffset(w, h, narrow ? 0 : -w * 0.22, narrow ? h * 0.2 : -h * 0.03, w, h);
  camera.updateProjectionMatrix();
}
addEventListener('resize', fit);
fit();

const clock = new THREE.Clock();
let lastGlow = -1;
renderer.setAnimationLoop(() => {
  const t = still ? 2 : clock.getElapsedTime();
  mouse.x += (mouse.tx - mouse.x) * 0.05; mouse.y += (mouse.ty - mouse.y) * 0.05;
  pcb.position.y = Math.sin(t * 0.9) * 3;
  pcb.rotation.set(0.10 + mouse.y * 0.16 + Math.sin(t * 0.5) * 0.02, -0.42 + mouse.x * 0.35 + Math.sin(t * 0.33) * 0.05, 0.07);
  pool.material.opacity = 0.85 + Math.sin(t * 0.9) * 0.12;
  if (t - lastGlow > 1 / 30) { paintGlow(t); lastGlow = t; }
  const pos = dustGeo.attributes.position;
  if (!still) {
    for (let i = 0; i < N; i++) { let y = pos.getY(i) + 0.05; if (y > 70) y = -40; pos.setY(i, y); }
    pos.needsUpdate = true;
  }
  renderer.render(scene, camera);
});
