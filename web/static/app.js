'use strict';
const $ = id => document.getElementById(id);
const svgEl = (tag, attrs, parent) => {
  const e = document.createElementNS('http://www.w3.org/2000/svg', tag);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  parent.append(e);
  return e;
};
const el = (tag, props = {}, ...children) => {
  const e = Object.assign(document.createElement(tag), props);
  e.append(...children);
  return e;
};

let board, rails, layer, view, picked, issues;

async function call(url, options) {
  let r;
  try {
    r = await fetch(url, options);
  } catch {
    throw new Error('ต่อเซิร์ฟเวอร์ไม่ได้ ลองใหม่อีกครั้ง');
  }
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'ข้อมูลไม่ถูกต้อง ลองตรวจช่องที่กรอกอีกครั้ง');
  return data;
}

async function busy(button, text, errorBox, work) {
  const label = button.textContent;
  button.disabled = true;
  button.textContent = text;
  errorBox.textContent = '';
  try {
    await work();
  } catch (e) {
    errorBox.textContent = e.message;
  } finally {
    button.disabled = false;
    button.textContent = label;
  }
}

/* ---------- อัปโหลด ---------- */
function showFile() {
  const f = $('gerber').files[0];
  $('gerber-name').textContent = f ? f.name : 'ลากไฟล์ .zip มาวาง หรือคลิกเพื่อเลือก';
  $('open').disabled = !f;
}
$('gerber').onchange = showFile;
for (const type of ['dragover', 'dragleave', 'drop']) {
  $('drop').addEventListener(type, e => {
    e.preventDefault();
    $('drop').classList.toggle('over', type === 'dragover');
    if (type === 'drop' && e.dataTransfer.files.length) {
      $('gerber').files = e.dataTransfer.files;
      showFile();
    }
  });
}
$('upload').onsubmit = e => {
  e.preventDefault();
  busy($('open'), 'กำลังอ่านบอร์ด…', $('upload-error'), async () => {
    const form = new FormData();
    form.append('gerber', $('gerber').files[0]);
    if ($('design').files[0]) form.append('design', $('design').files[0]);
    start(await call('/api/boards', {method: 'POST', body: form}));
  });
};
$('again').onclick = () => {
  $('upload').reset();
  showFile();
  $('work').hidden = $('again').hidden = true;
  $('start').hidden = false;
  $('file-name').textContent = '';
};

function start(data) {
  board = data;
  board.groups = {};  // ชื่อเส้น -> กลุ่มทองแดง
  for (const [g, name] of Object.entries(board.names)) (board.groups[name] ??= []).push(+g);
  rails = Object.keys(board.groups).filter(n => board.roles[n] === 'power')
    .map(name => ({name, groups: board.groups[name], amps: '', parts: board.parts[name] || []}));
  issues = [];
  picked = null;
  $('file-name').textContent = $('gerber').files[0].name;
  $('start').hidden = true;
  $('work').hidden = $('again').hidden = false;
  $('result').hidden = true;
  $('check-error').textContent = '';
  draw();
  setLayer(board.copper.some(c => c.layer === 'top') ? 'top' : 'bottom');
  fit();
  drawRails();
}

/* ---------- ภาพบอร์ด แกน y ของ Gerber ชี้ขึ้น จึงกลับด้านด้วย scale(1,-1) ---------- */
function draw() {
  const svg = $('board');
  svg.replaceChildren();
  const root = svgEl('g', {transform: 'scale(1,-1)'}, svg);
  const [x1, y1, x2, y2] = board.bounds;
  svgEl('rect', {class: 'mask', x: x1, y: y1, width: x2 - x1, height: y2 - y1}, root);
  board.layerNodes = {bottom: svgEl('g', {}, root), top: svgEl('g', {}, root)};
  board.root = root;
  board.paths = board.copper.map(c => {
    const p = svgEl('path', {d: c.path, 'fill-rule': 'nonzero'}, board.layerNodes[c.layer]);
    p.dataset.group = c.group;
    return {...c, node: p};
  });
  board.holeNode = svgEl('path', {class: 'hole', d: board.holes}, root);
  svgEl('path', {class: 'edge', d: board.outline}, root);
  board.boxes = svgEl('g', {}, root);
}

function paint() {
  const rail = new Set(rails.flatMap(r => r.groups)), on = new Set(picked?.groups);
  for (const p of board.paths) {
    p.node.setAttribute('class', ['copper', p.layer, p.layer !== layer && 'back', rail.has(p.group) && 'rail',
      on.has(p.group) && 'on'].filter(Boolean).join(' '));
  }
}

function setLayer(name) {
  layer = name;
  board.root.insertBefore(board.layerNodes[name], board.holeNode);
  for (const b of document.querySelectorAll('[data-layer]')) b.setAttribute('aria-pressed', b.dataset.layer === name);
  paint();
  drawBoxes();
}
for (const b of document.querySelectorAll('[data-layer]')) b.onclick = () => setLayer(b.dataset.layer);

function setView(v) {
  view = v;
  $('board').setAttribute('viewBox', `${v.x} ${v.y} ${v.w} ${v.h}`);
}
function zoomTo([x1, y1, x2, y2], margin) {
  const w = x2 - x1 + 2 * margin, h = y2 - y1 + 2 * margin;
  setView({x: x1 - margin, y: -y2 - margin, w, h});
}
const fit = () => zoomTo(board.bounds, Math.max(board.bounds[2] - board.bounds[0], board.bounds[3] - board.bounds[1]) * .08);
$('fit').onclick = fit;

function toBoard(e) {
  const p = new DOMPoint(e.clientX, e.clientY).matrixTransform($('board').getScreenCTM().inverse());
  return [p.x, p.y];
}
function zoomAt([x, y], k) {
  const w = view.w * k;
  if (w < .5 || w > 5000) return;
  setView({x: x - (x - view.x) * k, y: y - (y - view.y) * k, w, h: view.h * k});
}
$('board').addEventListener('wheel', e => {
  e.preventDefault();
  zoomAt(toBoard(e), Math.exp(e.deltaY * .0015));
}, {passive: false});

const fingers = new Map();
let moved = false, pressed = null;
$('board').onpointerdown = e => {
  if (!fingers.size) {
    moved = false;
    pressed = e.target;
  }
  fingers.set(e.pointerId, e);
  $('board').setPointerCapture(e.pointerId);
};
$('board').onpointermove = e => {
  const last = fingers.get(e.pointerId);
  if (!last) return;
  if (!moved && fingers.size === 1 && Math.hypot(e.clientX - last.clientX, e.clientY - last.clientY) < 4) return;
  moved = true;
  $('board').classList.add('drag');
  if (fingers.size === 1) {
    const [ax, ay] = toBoard(last), [bx, by] = toBoard(e);
    setView({...view, x: view.x + ax - bx, y: view.y + ay - by});
  } else {
    const other = [...fingers.values()].find(f => f.pointerId !== e.pointerId);
    const gap = f => Math.hypot(f.clientX - other.clientX, f.clientY - other.clientY);
    if (gap(e) > 1) zoomAt(toBoard(other), gap(last) / gap(e));
  }
  fingers.set(e.pointerId, e);
};
$('board').onpointerup = $('board').onpointercancel = e => {
  fingers.delete(e.pointerId);
  $('board').classList.remove('drag');
  if (e.type === 'pointerup' && !moved) pick(pressed?.dataset?.group);
};

function pick(group) {
  if (group === undefined) {
    picked = null;
  } else {
    const rail = rails.find(r => r.groups.includes(+group)), name = board.names[group];
    picked = {name: rail?.name || name, rail, groups: rail?.groups || (name ? board.groups[name] : [+group])};
  }
  $('picked').hidden = !picked;
  if (picked) {
    const parts = board.parts[board.names[group]] || [];
    $('picked-name').textContent = (picked.name || 'เส้นนี้ไม่มีชื่อ') + (parts.length ? ` ต่อกับ ${parts.slice(0, 5).join(', ')}` : '');
    $('picked-add').hidden = !!picked.rail;
  }
  paint();
}
$('picked-add').onclick = () => {
  let name = picked.name, n = 1;
  const used = new Set([...rails.map(r => r.name), ...Object.keys(board.groups)]);
  while (!name) {
    if (!used.has(`ไฟ ${n}`)) name = `ไฟ ${n}`;
    n++;
  }
  rails.push({name, groups: picked.groups, amps: '', parts: board.parts[name] || []});
  drawRails();
  stale();
  pick(picked.groups[0]);
  const row = $('rails').lastElementChild.querySelectorAll('input');
  row[picked.name in board.groups ? 1 : 0].select();
};

/* ---------- เส้นไฟและผลตรวจ ---------- */
// ผลเก่าใช้ไม่ได้แล้วเมื่อแก้เส้นไฟหรือกระแส
function stale() {
  if (!$('result').hidden) $('result-title').textContent = 'แก้ข้อมูลแล้ว กดตรวจอีกครั้ง';
}
function drawRails() {
  const named = Object.keys(board.groups).length;
  $('rails-note').textContent = !named
    ? 'Gerber นี้ไม่มีชื่อเส้น คลิกเส้นไฟบนภาพ แล้วกด "ตั้งเป็นเส้นไฟ"'
    : (board.roles_by === 'model' ? 'AI หาเส้นไฟให้แล้ว' : board.roles_by === 'mixed' ? 'AI ช่วยหาเส้นไฟบางส่วน ที่เหลือเดาจากชื่อ' : 'เดาเส้นไฟจากชื่อ')
      + ' ตรวจดูอีกครั้งแล้วกรอกกระแสสูงสุด ถ้าขาดเส้นไหนให้คลิกบนภาพ';
  $('rails').replaceChildren(...rails.map(r => {
    const name = el('input', {value: r.name, maxLength: 60, ariaLabel: 'ชื่อเส้นไฟ', oninput: () => { r.name = name.value; stale(); }});
    const amps = el('input', {type: 'number', min: .01, max: 100, step: 'any', value: r.amps, placeholder: '0.0',
      ariaLabel: `กระแสของ ${r.name} เป็นแอมป์`, oninput: () => { r.amps = amps.value; stale(); }});
    const remove = el('button', {textContent: 'ลบ', ariaLabel: `ลบ ${r.name} ออกจากเส้นไฟ`, onclick: () => {
      rails = rails.filter(x => x !== r);
      drawRails();
      stale();
      pick(undefined);
    }});
    const row = el('div', {className: 'rail-row'}, name, amps, 'A', remove);
    if (r.parts.length) row.append(el('small', {textContent: r.parts.slice(0, 4).join(', ')}));
    row.onfocusin = () => {
      picked = {name: r.name, rail: r, groups: r.groups};
      $('picked').hidden = true;
      paint();
    };
    return row;
  }));
  paint();
}

$('check').onclick = () => busy($('check'), 'กำลังตรวจ…', $('check-error'), async () => {
  if (rails.some(r => !r.name.trim())) throw new Error('ยังมีเส้นไฟที่ไม่มีชื่อ');
  const taken = rails.find(r => r.name.trim() in board.groups && board.groups[r.name.trim()] !== r.groups);
  if (taken) throw new Error(`มีเส้นอื่นชื่อ ${taken.name} อยู่แล้ว ใช้ชื่ออื่น`);
  const body = {rails: rails.map(r => ({name: r.name.trim(), groups: r.groups, amps: r.amps === '' ? null : +r.amps}))};
  const bad = body.rails.find(r => r.amps !== null && !(r.amps > 0 && r.amps <= 100));
  if (bad) throw new Error(`กระแสของ ${bad.name} ต้องมากกว่า 0 และไม่เกิน 100 A`);
  const result = await call(`/api/boards/${board.id}/check`,
    {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
  issues = result.issues;
  $('result').hidden = false;
  $('result-title').textContent = issues.length ? `พบ ${issues.length} เรื่อง` : 'ไม่พบปัญหาในข้อที่ตรวจ';
  $('issues').replaceChildren(...issues.map(i => {
    const b = el('button', {onclick: () => showIssue(i, b)}, el('span', {textContent: i.text}));
    return el('li', {}, b);
  }));
  $('skipped-box').hidden = !result.skipped.length;
  $('skipped').replaceChildren(...result.skipped.map(t => el('li', {textContent: t})));
  pick(undefined);
  drawBoxes();
});

function drawBoxes(active) {
  board.boxes.replaceChildren();
  for (const i of issues) {
    if (i.layer !== layer) continue;
    for (const [x1, y1, x2, y2] of i.boxes) {
      svgEl('rect', {class: i === active ? 'box on' : 'box', x: x1, y: y1, width: x2 - x1, height: y2 - y1}, board.boxes);
    }
  }
}
function showIssue(i, button) {
  for (const b of $('issues').querySelectorAll('button')) b.classList.toggle('on', b === button);
  setLayer(i.layer);
  drawBoxes(i);
  const b = i.boxes;
  zoomTo([Math.min(...b.map(v => v[0])), Math.min(...b.map(v => v[1])), Math.max(...b.map(v => v[2])), Math.max(...b.map(v => v[3]))], 3);
}
