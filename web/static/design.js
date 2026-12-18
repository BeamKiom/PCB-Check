'use strict';
/* ออกแบบวงจรจากประโยค: ถามสเปก → ฟอร์มแก้ค่า → ออกแบบ → เล่นขั้นตอน 5 ขั้น → โหลดไฟล์ */
(() => {
  const $ = id => document.getElementById(id);
  const el = (tag, props = {}, ...children) => {
    const e = Object.assign(document.createElement(tag), props);
    e.append(...children);
    return e;
  };

  // ช่องของแต่ละวงจร: [ช่อง, ชื่อ, หน่วยที่คนกรอก, คูณจากหน่วยฐาน]
  const CIRCUITS = {
    '555_astable': ['ไฟกะพริบ / กำเนิดความถี่ 555', [['freq_hz', 'ความถี่', 'Hz', 1], ['duty', 'duty', '%', 100], ['supply_v', 'ไฟเลี้ยง', 'V', 1]]],
    '555_monostable': ['ตั้งเวลา 555', [['time_s', 'เวลา', 'วินาที', 1], ['supply_v', 'ไฟเลี้ยง', 'V', 1]]],
    '555_pwm': ['PWM ปรับความเร็วมอเตอร์ 555', [['freq_hz', 'ความถี่', 'Hz', 1], ['supply_v', 'ไฟเลี้ยง', 'V', 1], ['load_a', 'กระแสมอเตอร์', 'A', 1]]],
    lm317: ['ภาคจ่ายไฟ LM317', [['vout_v', 'แรงดันออก', 'V', 1], ['vout_min_v', 'ปรับได้ตั้งแต่', 'V', 1], ['vout_max_v', 'ถึง', 'V', 1],
      ['vin_v', 'แรงดันเข้า', 'V', 1], ['load_a', 'กระแสโหลด', 'A', 1]]],
    opamp_noninv: ['ขยายสัญญาณ LM358 (ไม่กลับเฟส)', [['gain', 'ขยาย', 'เท่า', 1], ['gain_min', 'ปรับได้ตั้งแต่', 'เท่า', 1],
      ['gain_max', 'ถึง', 'เท่า', 1], ['supply_v', 'ไฟเลี้ยง', 'V', 1]]],
    led: ['ไฟ LED กับตัวต้านทาน', [['supply_v', 'ไฟเลี้ยง', 'V', 1], ['led_a', 'กระแส LED', 'mA', 1000], ['color', 'สี', '', 0]]],
  };
  const COLORS = { red: 'แดง', yellow: 'เหลือง', green: 'เขียว', blue: 'น้ำเงิน', white: 'ขาว' };
  // เล่นขั้นตอนการวาดเสมอ แม้เครื่องตั้งลดภาพเคลื่อนไหว (Windows ปิด Animation effects) เพราะการวาดทีละสายคือจุดที่ต้องการโชว์
  // (ผู้ใช้ขอ 18 ธ.ค.) มีปุ่มข้ามให้กดเสมอ ใส่ ?motion=off ในลิงก์ถ้าต้องการให้ขึ้นเสร็จทันที
  const still = { matches: new URLSearchParams(location.search).get('motion') === 'off' };
  if (!still.matches) document.documentElement.classList.add('motion-on');

  let current = null, play = 0;   // ผลล่าสุด และเลขรอบการเล่น (เปลี่ยนเมื่อกดข้าม/เล่นใหม่)

  async function call(url, body) {
    let r;
    try {
      r = await fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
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

  const round = v => Number(v.toPrecision(6)).toString();
  const shownValue = ([key, , , k], v) => v === null || v === undefined ? '' : key === 'color' ? v : round(v * k);

  /* ---------- ฟอร์มสเปก ---------- */
  // ชื่อวงจรแสดงเป็นข้อความอย่างเดียว (ผู้ใช้ขอ 18 ธ.ค.) จะเปลี่ยนวงจรให้พิมพ์ประโยคใหม่
  let circuit = null;
  function showCircuit(key) {
    circuit = key;
    $('maker-circuit').textContent = CIRCUITS[key][0];
  }

  function drawFields(spec, guessed = []) {
    const box = $('maker-fields');
    box.replaceChildren();
    for (const f of CIRCUITS[spec.circuit][1]) {
      const [key, label, unit] = f;
      let input;
      if (key === 'color') {
        input = el('select', { name: key }, el('option', { value: '', textContent: 'เดาให้' }),
          ...Object.entries(COLORS).map(([v, t]) => el('option', { value: v, textContent: t })));
        input.value = spec[key] || '';
      } else {
        input = el('input', { name: key, type: 'number', step: 'any', min: '0', inputMode: 'decimal', value: shownValue(f, spec[key]) });
        input.placeholder = 'เดาให้';
      }
      input.setAttribute('aria-label', label + (unit ? ` (${unit})` : ''));
      if (guessed.includes(key)) input.dataset.guess = input.value;
      const tag = guessed.includes(key) ? el('span', { className: 'guess', textContent: 'เดาให้' }) : '';
      box.append(el('label', {}, label + ' ', input, unit ? ' ' + unit : '', tag));
    }
  }

  function readFields() {
    const spec = { circuit };
    for (const f of CIRCUITS[circuit][1]) {
      const [key, , , k] = f;
      const input = $('maker-fields').querySelector(`[name="${key}"]`);
      const raw = input.value.trim();
      // ค่าที่ระบบเดาให้แล้วผู้ใช้ไม่ได้แก้ ให้ระบบเดาใหม่ตามค่าอื่นที่เปลี่ยน
      spec[key] = raw === '' || raw === input.dataset.guess ? null : key === 'color' ? raw : Number(raw) / k;
    }
    return spec;
  }

  /* ---------- ถามและออกแบบ ---------- */
  // นับว่าขอวงจรชนิดนี้มาแล้วกี่ครั้ง เพื่อให้ครั้งต่อไปได้หน้าตาใหม่ (จำในเครื่องผู้ใช้เท่านั้น)
  const turns = {};
  function nextTurn(kind) {
    const key = 'pcb-turn-' + kind;
    let n = turns[kind] ?? 0;
    try { n = Math.max(n, parseInt(localStorage.getItem(key), 10) || 0); } catch { /* เบราว์เซอร์ปิดที่เก็บข้อมูล */ }
    turns[kind] = (n + 1) % 1000;
    try { localStorage.setItem(key, turns[kind]); } catch { /* จำเฉพาะหน้านี้ */ }
    return n;
  }

  // look = แบบและผังที่ขอ: { turn, text } ให้เซิร์ฟเวอร์เลือก, { variant, layout } เลือกเอง, { after } แบบถัดไป
  async function design(spec, look) {
    current = await call('/api/design/build', { spec, ...look });
    current.asked = spec;   // สเปกก่อนเติมค่าที่เดา ใช้ตอนขอแบบอื่น
    showCircuit(spec.circuit);
    drawFields(current.spec, current.guessed);
    showResult();
  }

  $('maker-ask').addEventListener('submit', e => {
    e.preventDefault();
    busy($('maker-go'), 'กำลังอ่านประโยค…', $('maker-error'), async () => {
      const r = await call('/api/design/parse', { text: $('maker-text').value });
      $('maker-by').textContent = r.by === 'model' ? 'AI (โมเดล) เข้าใจว่า:' : 'อ่านด้วยกฎจับคำ (ไม่ได้ใช้โมเดล) เข้าใจว่า:';
      showCircuit(r.spec.circuit);
      drawFields(r.spec, r.guessed);
      $('maker-spec').hidden = false;
      if (r.problem) {
        $('maker-result').hidden = true;
        throw new Error(r.problem + ' แก้ค่าในช่องด้านล่างแล้วกดออกแบบใหม่');
      }
      await design(r.spec, { turn: nextTurn(r.spec.circuit), text: $('maker-text').value });
    });
  });

  for (const chip of document.querySelectorAll('#maker-ask .chip')) chip.addEventListener('click', () => {
    $('maker-text').value = chip.textContent;
    $('maker-ask').requestSubmit();
  });

  $('maker-spec').addEventListener('submit', e => {
    e.preventDefault();
    busy($('maker-again'), 'กำลังออกแบบ…', $('maker-spec-error'), () =>
      design(readFields(), current && current.spec.circuit === circuit ? { variant: current.variant, layout: current.layout } : {}));
  });

  const relook = (button, look) => busy(button, button.textContent, $('maker-look-error'), () => design(current.asked, look));
  $('look-next').addEventListener('click', e => relook(e.currentTarget, { after: [current.variant, current.layout] }));
  $('look-layout').addEventListener('click', e =>
    relook(e.currentTarget, { variant: current.variant, layout: (current.layout + 1) % current.layouts }));

  function showLooks(r) {
    $('maker-variants').replaceChildren(...r.variants.map(([key, name]) => {
      const b = el('button', { type: 'button', className: 'chip', textContent: name });
      b.setAttribute('aria-pressed', key === r.variant);
      b.addEventListener('click', () => relook(b, { variant: key, layout: r.layout }));
      return b;
    }));
    $('look-layout').title = `ผังที่ ${r.layout + 1} จาก ${r.layouts}`;
    $('maker-look-error').classList.toggle('note', r.switched);   // แค่แจ้งให้รู้ ไม่ใช่ข้อผิดพลาด
    $('maker-look-error').textContent = r.switched ? 'แบบเดิมทำตามค่าใหม่นี้ไม่ได้ จึงเปลี่ยนเป็นแบบมาตรฐานให้' : '';
  }

  /* ---------- แสดงผลและเล่นขั้นตอน ---------- */
  function chipsOf(r) {
    return CIRCUITS[r.spec.circuit][1].filter(([key]) => r.spec[key] !== null && r.spec[key] !== undefined).map(f => {
      const [key, label, unit] = f;
      const v = key === 'color' ? COLORS[r.spec[key]] : shownValue(f, r.spec[key]) + (unit ? ' ' + unit : '');
      return el('span', { className: 'spec-chip' + (r.guessed.includes(key) ? ' guessed' : '') }, label + ' ' + v);
    });
  }

  function showResult() {
    const r = current;
    showLooks(r);
    $('maker-chips').replaceChildren(el('span', { className: 'spec-chip circuit' }, r.title), ...chipsOf(r));
    $('maker-calc').replaceChildren(...r.steps.map(s => el('li', {}, s)));
    $('maker-actual').textContent = r.text + (r.warn ? ' (คลาดจากที่ขอเกิน 10%)' : '');
    $('maker-actual').classList.toggle('warn', r.warn);
    $('maker-check').textContent = r.check + (r.advice.length ? ' · ' + r.advice.join(' · ') : '');
    $('maker-check').className = r.ok ? 'ok' : 'bad';
    $('maker-parts').replaceChildren(...r.parts.map(([ref, value]) => el('li', {}, el('b', {}, ref), ' ' + value)));
    $('maker-figure').innerHTML = r.svg;   // SVG มาจากเซิร์ฟเวอร์ของเราเอง ไม่มีข้อความที่คนพิมพ์
    for (const w of $('maker-figure').querySelectorAll('.wire')) w.setAttribute('pathLength', '1');
    for (const b of [$('maker-kicad'), $('maker-easyeda')]) {
      b.disabled = !r.ok;
      b.title = r.ok ? '' : 'ตัวคำนวณตรวจซ้ำไม่ตรง ไม่ให้โหลด';
    }
    $('maker-result').hidden = false;
    $('maker-result').scrollIntoView({ behavior: still.matches ? 'auto' : 'smooth', block: 'nearest' });
    start();
  }

  const sleep = ms => new Promise(done => setTimeout(done, ms));
  const items = () => ({
    chips: [...$('maker-chips').children],
    calc: [...$('maker-calc').children],
    parts: [...$('maker-figure').querySelectorAll('.part')],
    wires: [...$('maker-figure').querySelectorAll('.wire')],
    steps: [...$('play-steps').children],
  });

  function finish() {
    play++;
    const all = items();
    $('maker-result').classList.remove('playing');
    for (const e of [...all.chips, ...all.calc, ...all.parts, ...all.wires]) e.classList.add('shown');
    all.steps.forEach(s => { s.classList.remove('now'); s.classList.add('done'); });
    $('play-skip').hidden = true;
  }

  async function start() {
    if (still.matches) return finish();
    const turn = ++play;
    const all = items();
    const live = () => turn === play;
    $('maker-result').classList.add('playing');
    $('play-skip').hidden = false;
    for (const e of [...all.chips, ...all.calc, ...all.parts, ...all.wires]) e.classList.remove('shown');
    all.steps.forEach(s => s.classList.remove('now', 'done'));
    // [รายการ, เวลาต่อชิ้น ms]: อุปกรณ์วางทีละตัว สายลากทีละเส้นช้าพอให้เห็น (PWM 38 เส้น ≈ 11 วินาที)
    const spread = (list, total) => Math.min(450, total / Math.max(1, list.length));
    const stages = [
      [all.chips, spread(all.chips, 1400)], [all.calc, spread(all.calc, 1800)], [all.parts, 250], [all.wires, 300], [[], 600],
    ];
    for (const [i, [list, gap]] of stages.entries()) {
      if (!live()) return;
      all.steps[i].classList.add('now');
      for (const e of list) {
        if (!live()) return;
        e.classList.add('shown');
        await sleep(gap);
      }
      if (!list.length) await sleep(gap);
      all.steps[i].classList.replace('now', 'done');
    }
    if (live()) finish();
  }

  $('play-skip').addEventListener('click', finish);
  $('play-again').addEventListener('click', start);

  for (const [id, format] of [['maker-kicad', 'kicad'], ['maker-easyeda', 'easyeda']]) $(id).addEventListener('click', () => {
    if (current) location.href = `/api/design/${encodeURIComponent(current.key)}/download?format=${format}`;
  });
})();
