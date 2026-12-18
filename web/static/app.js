'use strict';
// หน้า app แยกเป็น 2 มุม: ?page=design แสดงแค่ออกแบบวงจร, ?page=check (ค่าเริ่ม) แสดงแค่ตรวจ PCB
document.body.dataset.page = new URLSearchParams(location.search).get('page') === 'design' ? 'design' : 'check';
for (const a of document.querySelectorAll('.pages a')) if (a.dataset.for === document.body.dataset.page) a.setAttribute('aria-current', 'page');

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

let board, rails, layer, view, picked, issues, advice;
let checked = false, outdated = false, passedCount = 0;  // ผลของการกดตรวจครั้งล่าสุด
let fixed = null, version = 'before';  // ผลของปุ่มขยายเส้น และภาพที่กำลังดู (ก่อน/หลังแก้)
const shown = () => version === 'after' ? fixed.drawing : board;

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
  button.setAttribute('aria-busy', 'true');
  button.textContent = text;
  errorBox.textContent = '';
  try {
    await work();
  } catch (e) {
    errorBox.textContent = e.message;
  } finally {
    button.disabled = false;
    button.removeAttribute('aria-busy');
    button.textContent = label;
  }
}

/* ---------- อัปโหลด ---------- */
function showFile() {
  const f = $('gerber').files[0];
  $('gerber-name').textContent = f ? f.name : 'ลากไฟล์ Gerber (.zip) มาวาง';
  $('gerber-hint').textContent = f ? 'คลิกเพื่อเปลี่ยนไฟล์' : 'หรือคลิกเพื่อเลือกไฟล์';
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
  busy($('open'), 'กำลังอ่านบอร์ด อาจใช้เวลาราว 10 วินาที', $('upload-error'), async () => {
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
  document.body.classList.add('at-start');
  $('file-name').textContent = '';
};

function start(data) {
  board = data;
  board.groups = {};  // ชื่อเส้น -> กลุ่มทองแดง
  for (const [g, name] of Object.entries(board.names)) (board.groups[name] ??= []).push(+g);
  // เส้นไฟก่อน แล้วตามด้วยกราวด์ ช่องกระแสเติมค่าที่เดาไว้ล่วงหน้า
  const order = {power: 0, ground: 1};
  rails = Object.keys(board.groups).filter(n => board.roles[n] in order)
    .sort((a, b) => order[board.roles[a]] - order[board.roles[b]])
    .map(name => newRail(name, board.groups[name]));
  issues = [];
  advice = null;
  picked = view = null;
  $('file-name').textContent = $('gerber').files[0].name;
  $('start').hidden = true;
  document.body.classList.remove('at-start');
  $('work').hidden = $('again').hidden = false;
  checked = outdated = false;
  passedCount = 0;
  resetWiden();
  $('result').hidden = $('passed-section').hidden = true;
  $('before-check').hidden = false;
  $('check-error').textContent = '';
  $('summary').classList.remove('old');
  draw();
  setLayer(board.copper.some(c => c.layer === 'top') ? 'top' : 'bottom');
  fit();
  drawRails();
  drawCircuits();
  drawAdvice();
  drawSummary();
  showTab('result');
}

/* ---------- แท็บและกล่องสรุป ---------- */
const tabs = ['result', 'circuits', 'rails'];
function showTab(name) {
  for (const t of tabs) {
    $('tab-' + t).hidden = t !== name;
    const b = $('tab-btn-' + t);
    b.setAttribute('aria-selected', t === name);
    b.tabIndex = t === name ? 0 : -1;
  }
  $('tab-' + name).parentElement.scrollTop = 0;
}
for (const b of document.querySelectorAll('aside [data-tab]')) b.addEventListener('click', () => {
  showTab(b.dataset.tab);
  const to = b.dataset.jump && $(b.dataset.jump);
  if (to && !to.hidden) to.scrollIntoView({block: 'start', behavior: calm.matches ? 'auto' : 'smooth'});
});
document.querySelector('.tabs').addEventListener('keydown', e => {  // ลูกศรซ้ายขวาเลื่อนแท็บ
  const step = {ArrowRight: 1, ArrowLeft: -1}[e.key];
  if (!step) return;
  const now = tabs.findIndex(t => !$('tab-' + t).hidden), next = tabs[(now + step + tabs.length) % tabs.length];
  showTab(next);
  $('tab-btn-' + next).focus();
});

function drawSummary() {
  const set = (id, number, text) => {
    $(id).querySelector('b').textContent = number;
    $(id).querySelector('span').textContent = text;
  };
  if (!checked) set('sum-issues', '–', 'ยังไม่ได้ตรวจ');
  else set('sum-issues', issues.length, issues.length ? 'ต้องแก้' : 'ไม่มีจุดต้องแก้');
  $('sum-issues').classList.toggle('bad', !checked || issues.length > 0);
  $('sum-issues').classList.toggle('good', checked && !issues.length);
  if (!board.has_design) set('sum-advice', '–', 'ไม่มีไฟล์โปรเจกต์');
  else set('sum-advice', board.advice.length, 'ข้อแนะนำ');
  if (!checked) set('sum-passed', '–', 'ยังไม่ได้ตรวจ');
  else set('sum-passed', passedCount, 'ผ่าน');
  $('summary').classList.toggle('old', outdated);
  $('summary').title = outdated ? 'แก้ข้อมูลแล้ว กดตรวจอีกครั้ง' : '';
}

/* ---------- ภาพบอร์ด แกน y ของ Gerber ชี้ขึ้น จึงกลับด้านด้วย scale(1,-1) ---------- */
function newRail(name, groups) {
  const guess = board.guesses[name];
  return {name, groups, guess, amps: guess ? String(guess.amps) : '', guessed: !!guess, parts: board.parts[name] || []};
}

function draw() {
  const svg = $('board'), d = shown();
  svg.replaceChildren();
  const root = svgEl('g', {transform: 'scale(1,-1)'}, svg);
  const [x1, y1, x2, y2] = d.bounds;
  svgEl('rect', {class: 'mask', x: x1, y: y1, width: x2 - x1, height: y2 - y1}, root);
  board.layerNodes = {bottom: svgEl('g', {}, root), top: svgEl('g', {}, root)};
  board.root = root;
  board.paths = d.copper.map(c => {
    const p = svgEl('path', {d: c.path, 'fill-rule': 'nonzero'}, board.layerNodes[c.layer]);
    p.dataset.group = c.group;
    return {...c, node: p};
  });
  board.holeNode = svgEl('path', {class: 'hole', d: d.holes}, root);
  svgEl('path', {class: 'edge', d: d.outline}, root);
  board.boxes = svgEl('g', {}, root);
}

function paint() {
  const rail = new Set((version === 'after' ? fixed.rails : rails).flatMap(r => r.groups)), on = new Set(picked?.groups);
  for (const p of board.paths) {
    p.node.setAttribute('class', ['copper', p.pad && 'pad', p.layer !== layer && 'back', rail.has(p.group) && 'rail',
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
  // หมายเลขจุดต้องอ่านออกเท่าเดิมไม่ว่าจะซูมแค่ไหน
  const box = $('board').getBoundingClientRect(), size = 17 * Math.max(v.w / box.width, v.h / box.height);
  for (const t of board.boxes.querySelectorAll('.tag')) t.setAttribute('font-size', size);
}
const calm = matchMedia('(prefers-reduced-motion: reduce)');
let flight = 0;
function flyTo(to) {
  const from = view, begin = performance.now(), me = ++flight;
  if (!from || calm.matches || document.hidden) return setView(to);
  const step = now => {
    if (me !== flight) return;
    const t = Math.min(1, (now - begin) / 280), k = 1 - (1 - t) ** 3;
    setView(Object.fromEntries(['x', 'y', 'w', 'h'].map(a => [a, from[a] + (to[a] - from[a]) * k])));
    if (t < 1) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}
function zoomTo([x1, y1, x2, y2], margin) {
  const w = x2 - x1 + 2 * margin, h = y2 - y1 + 2 * margin;
  flyTo({x: x1 - margin, y: -y2 - margin, w, h});
}
function fit() {  // เผื่อที่บนล่างให้แถบปุ่มและคำอธิบายสี จะได้ไม่บังบอร์ด
  const [x1, y1, x2, y2] = shown().bounds, box = $('board').getBoundingClientRect();
  const k = Math.max((x2 - x1) / (box.width - 48), (y2 - y1) / (box.height - 144)), w = k * box.width, h = k * box.height;
  flyTo({x: (x1 + x2 - w) / 2, y: -(y1 + y2 + h) / 2, w, h});
}
$('fit').onclick = fit;
for (const [id, k] of [['zoom-in', .7], ['zoom-out', 1 / .7]]) {
  $(id).onclick = () => zoomAt([view.x + view.w / 2, view.y + view.h / 2], k);
}

function toBoard(e) {
  const p = new DOMPoint(e.clientX, e.clientY).matrixTransform($('board').getScreenCTM().inverse());
  return [p.x, p.y];
}
function zoomAt([x, y], k) {
  const w = view.w * k;
  flight++;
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
  flight++;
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
  if (version === 'after') group = undefined;  // ภาพหลังแก้ดูได้อย่างเดียว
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
  rails.push(newRail(name, picked.groups));
  showTab('rails');
  drawRails();
  stale();
  pick(picked.groups[0]);
  const row = $('rails').lastElementChild.querySelectorAll('input');
  row[picked.name in board.groups ? 1 : 0].select();
};

/* ---------- เส้นไฟและผลตรวจ ---------- */
// ผลเก่าใช้ไม่ได้แล้วเมื่อแก้เส้นไฟหรือกระแส
function stale() {
  if (fixed) {
    $('widen-title').textContent = 'แก้ข้อมูลเส้นไฟแล้ว กดปุ่มแก้อีกครั้ง';
    $('widen-download').disabled = true;
  }
  if (!checked) return;
  outdated = true;
  $('result-title').textContent = 'แก้ข้อมูลแล้ว กดตรวจอีกครั้ง';
  drawSummary();
}
function drawRails() {
  const named = Object.keys(board.groups).length;
  $('rails-note').textContent = !named
    ? 'ไฟล์นี้ไม่มีชื่อเส้น คลิกเส้นไฟบนภาพ แล้วกด "ตั้งเป็นเส้นไฟ"'
    : (board.roles_by === 'model' ? 'AI หาเส้นไฟให้แล้ว' : board.roles_by === 'mixed' ? 'AI ช่วยหาเส้นไฟบางส่วน ที่เหลือเดาจากชื่อ' : 'เดาเส้นไฟจากชื่อ')
      + (Object.keys(board.guesses).length ? ' และเดากระแสจากอุปกรณ์ไว้ให้ แก้ได้ถ้าไม่ตรง' : ' ตรวจดูอีกครั้งแล้วกรอกกระแส')
      + ' ถ้าขาดเส้นไหนให้คลิกบนภาพ';
  $('rails').replaceChildren(...rails.map(r => {
    const name = el('input', {value: r.name, maxLength: 60, ariaLabel: 'ชื่อเส้นไฟ', oninput: () => { r.name = name.value; stale(); }});
    const amps = el('input', {type: 'number', min: .01, max: 100, step: 'any', value: r.amps, placeholder: '0.0',
      className: r.guessed ? 'guess' : '', ariaLabel: `กระแสของ ${r.name} เป็นแอมป์`, oninput: () => {
        r.amps = amps.value;
        r.guessed = false;
        amps.className = '';
        back.hidden = !r.guess;
        stale();
      }});
    const back = el('button', {type: 'button', className: 'link', textContent: 'ใช้ค่าที่เดา', hidden: !r.guess || r.guessed,
      onclick: () => {
        r.amps = String(r.guess.amps);
        r.guessed = true;
        drawRails();
        stale();
      }});
    const remove = el('button', {textContent: 'ลบ', ariaLabel: `ลบ ${r.name} ออกจากเส้นไฟ`, onclick: () => {
      rails = rails.filter(x => x !== r);
      drawRails();
      stale();
      pick(undefined);
    }});
    const more = el('div', {className: 'rail-more', hidden: !r.open}, railInfo(r, back));
    if (r.parts.length) more.append(el('small', {textContent: 'ต่อกับ ' + r.parts.slice(0, 4).join(', ')}));
    const open = el('button', {type: 'button', className: 'open', textContent: '▾', ariaLabel: `รายละเอียดของ ${r.name}`,
      ariaExpanded: !!r.open, onclick: () => {
        r.open = !r.open;
        more.hidden = !r.open;
        open.ariaExpanded = r.open;
      }});
    const row = el('div', {className: 'rail-row'}, name, el('div', {className: 'amps'}, amps, el('span', {textContent: 'A'})), open, remove);
    if (r.guess && !r.guess.sure && r.guessed) row.append(el('span', {className: 'unsure', textContent: '⚠ กระแสที่เดาไว้ไม่แน่ใจ ตรวจดูอีกครั้ง'}));
    row.append(more);
    row.onfocusin = () => {
      picked = {name: r.name, rail: r, groups: r.groups};
      $('picked').hidden = true;
      paint();
    };
    return row;
  }));
  paint();
}

function railInfo(r, back) {
  const info = el('p', {className: 'rail-info'});
  const cap = board.capacity[r.name.trim()];
  if (cap) info.append(el('span', {textContent: `กว้าง ${cap.width.toFixed(2)} mm → รับได้ ~${fmt(cap.amps)} A`}));
  const g = r.guess;
  if (!g) {
    if (r.amps === '') info.append(el('span', {className: 'unknown', textContent: 'ไม่รู้กระแส ใส่เองได้'}));
  } else {
    const from = board.roles[r.name] === 'ground' ? 'ตามเส้นไฟที่มากที่สุด'
      : 'จาก ' + g.by.map(ref => ((board.parts[r.name] || []).find(p => p.startsWith(ref + ' (')) || ref).replace(/ \((.*)\)$/, ' $1')).join(', ');
    info.append(el('span', {className: r.guessed ? 'guess' : 'old', textContent: `คาดว่า ~${fmt(g.amps)} A (${from})`}));
  }
  info.append(back);
  return info;
}
const fmt = a => String(+a.toFixed(a < .1 ? 2 : 1));  // 2 ไม่ใช่ 2.0, 1.45 เป็น 1.5

function drawAdvice() {
  $('advice-box').hidden = !board.has_design;
  $('advice-note').textContent = !board.has_design ? '' : (board.advice.length
    ? 'ตรวจตามหลักทั่วไปจากไฟล์โปรเจกต์ ไม่ใช่ข้อผิดพลาดเสมอไป คลิกเพื่อดูตำแหน่ง'
    : 'ไม่พบการต่อที่ผิดหลักทั่วไป') + (board.placement_ok ? ` · ระยะวาง: ผ่าน ${board.placement_ok} คู่` : '');
  $('advice').replaceChildren(...board.advice.map(a => {
    const b = el('button', {onclick: () => showAdvice(a, b)}, el('span', {}, ...withNumbers(a.text)));
    return el('li', {}, b);
  }));
}
function drawCircuits() {
  $('circuits-box').hidden = !board.has_design;
  $('no-design').hidden = board.has_design;
  const known = board.circuits.filter(c => c.by !== 'model').length, guessed = board.circuits.length - known;
  $('board-line').textContent = !board.circuits.length ? 'ไม่พบวงจรที่รู้จัก'
    : `พบ ${board.circuits.length} วงจร` + (guessed ? ` (รู้จากตาราง ${known} · AI เดา ${guessed})` : '') + ' คลิกเพื่อดูตำแหน่ง';
  $('circuits').replaceChildren(...board.circuits.map(c => {
    const mark = c.calc?.ok === true ? '✅ ' : c.calc?.ok === false ? '⚠ ' : '';
    const b = el('button', {onclick: () => showAdvice(c, b)},
      el('span', {className: 'ref', textContent: `${c.ref} ${c.value}`}),
      el('span', {className: c.by === 'model' ? 'name guess' : 'name', textContent: (c.by === 'model' ? 'คาดว่า: ' : '') + c.name}));
    if (c.calc) b.append(el('span', {className: 'calc'}, mark, ...withNumbers(c.calc.text)));
    if (c.calc?.ok === true) b.append(el('span', {className: 'ok', textContent: `ตรงกับชื่อเส้น (${fmtV(c.calc.want)})`}));
    if (c.calc?.fix) b.append(el('span', {className: 'fix'}, ...withNumbers(c.calc.fix)));
    if (!c.calc && c.note) b.append(el('span', {className: 'note', textContent: 'คำนวณไม่ได้: ' + c.note}));
    if (c.by === 'model') b.append(el('span', {className: 'note', textContent: 'ชื่อนี้มาจากโมเดล ไม่ได้คำนวณสูตรให้'}));
    return el('li', {}, b);
  }));
}
const fmtV = v => `${+v.toFixed(2)} V`;
// ตัวเลขที่มีหน่วยเป็นตัวหนา อ่านค่าที่สำคัญได้ทันที
const unit = /(\d+(?:\.\d+)?\s?(?:kΩ|MΩ|Ω|mm|mA|A|V|kHz|Hz|uF|µF|nF|pF|uH|µH)(?![A-Za-z]))/;
function withNumbers(text) {
  return String(text).split(unit).map((part, i) => i % 2 ? el('strong', {textContent: part}) : document.createTextNode(part));
}

function showAdvice(a, button) {
  for (const b of document.querySelectorAll('#advice button, #circuits button, #widen-short button')) b.classList.toggle('on', b === button);
  advice = a;
  drawBoxes();
  if (!a.boxes.length) return;
  const b = a.boxes;
  zoomTo([Math.min(...b.map(v => v[0])), Math.min(...b.map(v => v[1])), Math.max(...b.map(v => v[2])), Math.max(...b.map(v => v[3]))], 4);
}

$('check').onclick = () => busy($('check'), 'กำลังตรวจ…', $('check-error'), async () => {
  if (rails.some(r => !r.name.trim())) throw new Error('ยังมีเส้นไฟที่ไม่มีชื่อ');
  const taken = rails.find(r => r.name.trim() in board.groups && board.groups[r.name.trim()] !== r.groups);
  if (taken) throw new Error(`มีเส้นอื่นชื่อ ${taken.name} อยู่แล้ว ใช้ชื่ออื่น`);
  const body = {rails: rails.map(r => ({name: r.name.trim(), groups: r.groups, amps: r.amps === '' ? null : +r.amps,
    guessed: r.guessed && r.amps !== ''}))};
  const bad = body.rails.find(r => r.amps !== null && !(r.amps > 0 && r.amps <= 100));
  if (bad) throw new Error(`กระแสของ ${bad.name} ต้องมากกว่า 0 และไม่เกิน 100 A`);
  const result = await call(`/api/boards/${board.id}/check`,
    {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
  issues = result.issues;
  checked = true;
  outdated = false;
  passedCount = result.passed.length;
  $('result').hidden = $('passed-section').hidden = false;
  $('before-check').hidden = true;
  $('result-title').textContent = issues.length ? `พบ ${issues.length} เรื่อง` : 'ไม่พบปัญหาในข้อที่ตรวจ';
  $('issues').replaceChildren(...issues.map((i, n) => {
    const b = el('button', {onclick: () => showIssue(i, b)}, el('b', {textContent: n + 1}), el('span', {}, ...withNumbers(i.text)));
    if (i.required) b.append(gauge(i));
    return el('li', {}, b);
  }));
  $('passed-box').hidden = !result.passed.length;
  $('passed').replaceChildren(...result.passed.map(t => el('li', {textContent: t})));
  const skipped = [...result.skipped, ...board.advice_skipped];
  $('skipped-box').hidden = !skipped.length;
  $('skipped').replaceChildren(...skipped.map(t => el('li', {textContent: t})));
  Object.assign(board.capacity, result.capacity);
  drawRails();
  pick(undefined);
  resetWiden();
  $('widen-box').hidden = !(board.has_design && issues.some(i => i.rule === 'power_width'));
  drawReroute();
  drawBoxes();
  drawSummary();
  showTab('result');
});

/* ---------- ปุ่ม A: ขยายเส้นที่แคบ ---------- */
function resetWiden() {
  fixed = null;
  if (version !== 'before') setVersion('before');
  $('versions').hidden = $('widen-result').hidden = $('widen-box').hidden = true;
  $('widen-error').textContent = '';
}
function setVersion(v) {
  version = v;
  for (const b of document.querySelectorAll('[data-version]')) b.setAttribute('aria-pressed', b.dataset.version === v);
  pick(undefined);
  draw();
  setLayer(layer);
}
for (const b of document.querySelectorAll('[data-version]')) b.onclick = () => setVersion(b.dataset.version);

const LAYER_TH = {top: 'ด้านบน', bottom: 'ด้านล่าง'};
const railBody = () => ({rails: rails.map(r => ({name: r.name.trim(), groups: r.groups, amps: r.amps === '' ? null : +r.amps,
  guessed: r.guessed && r.amps !== ''}))});
const post = (url, body) => call(url, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
const WARNING = {
  widened: 'ไฟล์นี้ไม่ตรงกับโปรเจกต์ EasyEDA ของคุณแล้ว ถ้าแก้ในโปรแกรมต่อ ให้แก้ตามรูปนี้ด้วย',
  rerouted: 'เส้นทางใหม่ต่างจากเดิมทั้งบอร์ด ถ้าแก้ในโปรแกรมต่อ ให้ลากตามรูปนี้ และไล่ดูทุกเส้นก่อนสั่งผลิต',
};

$('widen').onclick = () => busy($('widen'), 'กำลังขยายและตรวจซ้ำ…', $('widen-error'), async () => {
  const r = await post(`/api/boards/${board.id}/widen`, railBody());
  const nets = [...new Set(r.changed.map(c => c.net))];
  showFix(r, 'widened', !r.changed.length ? (r.short.length
      ? 'ไม่มีท่อนไหนที่ขยายได้ เพราะชิดเส้นอื่นอยู่แล้ว' : 'ไม่มีเส้นไฟที่แคบเกินกระแสที่กรอกไว้')
    : `ขยายแล้ว ${r.changed.length} ท่อน (${nets.join(', ')})` + passText(r));
});

/* ---------- ปุ่ม B: จัดเส้นใหม่ทั้งบอร์ด ---------- */
function drawReroute() {
  const opt = board.reroute;
  $('reroute-tools').hidden = !opt;
  if (!opt) return;
  $('reroute-layer').replaceChildren(...['bottom', 'top'].map(l => el('option', {value: l, disabled: !!opt.blocked[l],
    selected: l === opt.default, textContent: LAYER_TH[l] + (opt.blocked[l] ? ' (เลือกไม่ได้)' : '')})));
  $('reroute').disabled = $('reroute-layer').disabled = !!opt.reason || !opt.layers.length;
  $('reroute-why').textContent = opt.reason || Object.values(opt.blocked).join(' · ');
}
$('reroute').onclick = () => busy($('reroute'), 'กำลังจัดเส้น อาจใช้เวลาถึง 1 นาที…', $('widen-error'), async () => {
  const r = await post(`/api/boards/${board.id}/reroute`, {...railBody(), layer: $('reroute-layer').value});
  const where = LAYER_TH[$('reroute-layer').value];
  showFix(r, 'rerouted', r.unrouted.length ? `ลากเส้น ${r.unrouted.join(', ')} ไม่ครบ จึงไม่ให้โหลด`
    : r.drawing ? `จัดเส้นใหม่${where}แล้ว` + (r.changed.length ? ` และขยายเส้นไฟอีก ${r.changed.length} ท่อน` : '') + passText(r)
    : 'จัดเส้นใหม่ไม่สำเร็จ จึงไม่ให้โหลด');
  if (r.unrouted.length) $('widen-notes').prepend(el('li', {textContent: 'ลองเลือกชั้นอื่น หรือขยับอุปกรณ์ที่อยู่ใกล้เส้นนั้นใน EasyEDA แล้วอัปโหลดใหม่'}));
});

function passText(r) {
  const left = r.check ? r.check.issues.filter(i => i.rule === 'power_width').length : null;
  return r.ok ? ' ตรวจไฟล์ใหม่ซ้ำแล้วผ่าน' + (left ? ` · ยังแคบอยู่ ${left} จุด` : ' · เส้นไฟกว้างพอทุกจุดแล้ว')
    : ' แต่ตรวจซ้ำไม่ผ่าน จึงไม่ให้โหลด';
}

// ผลของปุ่ม A และ B ใช้การ์ดเดียวกัน
function showFix(r, kind, title) {
  fixed = r.drawing ? r : null;
  $('widen-result').hidden = false;
  $('widen-title').replaceChildren(...withNumbers(title));
  $('widen-title').className = r.ok ? 'good' : 'bad';
  $('widen-warning').textContent = WARNING[kind];
  const SHOW = 6;
  $('widen-short').replaceChildren(...r.short.slice(0, SHOW).map(s => {
    const text = `${s.net} ${LAYER_TH[s.layer]}: ตรงนี้ขยายได้แค่ ${s.got.toFixed(2)} mm (ต้องการ ${s.need.toFixed(2)} mm) ลองจัดเส้นใหม่ หรือแก้เอง`;
    const b = el('button', {onclick: () => showAdvice({boxes: [s.box]}, b)}, el('span', {}, ...withNumbers(text)));
    return el('li', {}, b);
  }));
  if (r.short.length > SHOW) $('widen-short').append(el('li', {className: 'more', textContent: `และอีก ${r.short.length - SHOW} จุด`}));
  const notes = kind === 'widened' && !r.changed.length ? r.untouched : [...r.problems, ...r.untouched];
  $('widen-notes').replaceChildren(...notes.map(t => el('li', {textContent: t})));
  $('widen-download').disabled = !r.download;
  $('widen-download').dataset.key = r.download || '';
  $('versions').hidden = !fixed;
  if (fixed) setVersion('after');
  else if (version !== 'before') setVersion('before');
}
$('widen-download').onclick = () => { location.href = `/api/fixes/${$('widen-download').dataset.key}`; };

function gauge(i) {
  const row = el('span', {className: 'gauge'}, el('strong', {textContent: `${i.measured.toFixed(2)} mm`}));
  const bar = svgEl('svg', {viewBox: '0 0 100 8', preserveAspectRatio: 'none', 'aria-hidden': true}, row);
  svgEl('rect', {width: Math.max(2, 100 * i.measured / i.required), height: 8}, bar);
  row.append(el('span', {textContent: `ควร ${i.required.toFixed(2)} mm`}));
  return row;
}

function drawBoxes(active) {
  board.boxes.replaceChildren();
  for (const [n, i] of (version === 'after' ? fixed.check?.issues || [] : issues).entries()) {
    if (i.layer && i.layer !== layer) continue;  // ขอบบอร์ดไม่มีด้าน
    for (const [x1, y1, x2, y2] of i.boxes) {
      svgEl('rect', {class: i === active ? 'box on' : 'box', x: x1, y: y1, width: x2 - x1, height: y2 - y1}, board.boxes);
    }
    const [x1, , , y2] = i.boxes[0];
    svgEl('text', {class: 'tag', x: x1, y: -y2, dy: '-.3em', transform: 'scale(1,-1)'}, board.boxes).textContent = n + 1;
  }
  for (const [x1, y1, x2, y2] of advice?.boxes || []) {
    svgEl('rect', {class: 'box advice', x: x1, y: y1, width: x2 - x1, height: y2 - y1}, board.boxes);
  }
  if (advice?.rule === 'placement' && advice.boxes.length === 2) {  // เส้นเชื่อมสองขาที่อยู่ห่างกัน
    const [a, b] = advice.boxes.map(([x1, y1, x2, y2]) => [(x1 + x2) / 2, (y1 + y2) / 2]);
    svgEl('line', {class: 'gap-line', x1: a[0], y1: a[1], x2: b[0], y2: b[1]}, board.boxes);
  }
  if (view) setView(view);
}
function showIssue(i, button) {
  for (const b of $('issues').querySelectorAll('button')) b.classList.toggle('on', b === button);
  if (i.layer) setLayer(i.layer);
  drawBoxes(i);
  const b = i.boxes;
  zoomTo([Math.min(...b.map(v => v[0])), Math.min(...b.map(v => v[1])), Math.max(...b.map(v => v[2])), Math.max(...b.map(v => v[3]))], 3);
}
