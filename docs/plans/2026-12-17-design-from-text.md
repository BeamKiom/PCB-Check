# พิมพ์ประโยคแล้วได้วงจร — แผนลงมือ

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** คนพิมพ์ประโยคไทยว่าอยากได้วงจรอะไร (6 แบบที่เรียนมา) แล้วเว็บเลือกค่าอุปกรณ์ วาด schematic ให้ดู และโหลดเป็นโปรเจกต์ KiCad ได้ โดยมีโมเดลรุ่น 3 แปลงประโยคเป็นสเปก

**Architecture:** แพ็กเกจใหม่ `pcb_checker/design/` แบ่งเป็นขั้น: สเปก → เลือกค่า → แม่แบบวงจร (ประกาศเส้นเอง + วาดด้วยมือ) → ตรวจซ้ำด้วย `find_circuits` → เขียน `.kicad_sch` และ SVG
ประโยค → สเปก ใช้กฎจับคำก่อน (งานที่ 2) ส่วนโมเดลเสียบเข้ามาทีหลัง (งานที่ 8) **ส่วนวาดวงจรจึงเสร็จและใช้ได้ก่อนเทรน** (ผู้ใช้ขอ 17 ธ.ค.: "วาดวงจรก่อน")

**Tech Stack:** Python 3 + FastAPI เดิม, JS ธรรมดาใน `web/static`, KiCad 9 S-expression (`version 20250114`), Qwen3-1.7B LoRA (ชุดเทรนเดิม `train/`)

**Spec:** `docs/2026-12-17-design-from-text-design.md`

## Global Constraints

- 6 วงจรเท่านั้น: `555_astable`, `555_monostable`, `555_pwm`, `lm317`, `opamp_noninv`, `led` และ `unknown`
- ช่องสเปกและค่าที่เดาให้ตามตารางข้อ 4 ของ spec ทุกตัวอักษร (เช่น 555_pwm เดา 25 kHz, 12 V, 1 A; LED เดา 10 mA สีแดง)
- ช่วงที่รับ: 555 ความถี่ 0.1 Hz–100 kHz; LM317 Vout 1.25 V ถึง Vin−3 V และไม่เกิน 37 V; gain 1–100; PWM โหลดไม่เกิน 5 A
- ค่าอุปกรณ์: R จาก E12 (10 Ω–1 MΩ), C จาก E6 (1 nF–1000 µF), ตัวต้านทานปรับค่า 1k/5k/10k/50k/100k/500k/1M; 555 ใช้ Ra ≥ 1 kΩ; LM317 R1 = 240 Ω
- Vf ของ LED: แดง 2.0, เหลือง 2.1, เขียว 2.2, น้ำเงิน/ขาว 3.0 V
- คลาดเกิน 10% ขึ้นเตือน; ค่าจากตัวคำนวณเดิมต้องตรงกับตัวออกแบบ คลาดไม่เกิน 0.5% ไม่งั้นห้ามส่งไฟล์
- `.kicad_sch` รูปแบบ `(version 20250114)` สัญลักษณ์คัดลอกจาก schematic ของผู้ใช้ (`วงจรเทส/project-…/project/**/*.kicad_sch`) ยกเว้น LED ที่เขียนเอง
- ห้ามเปลี่ยน `data/test.jsonl`, `data/test_current.jsonl`, `data/test_circuit.jsonl` (`tests/test_circuits_data.py::test_old_tests_unchanged` ต้องผ่าน)
- ใช้แค่ `ssh ubuntu2` ห้าม `ssh ubuntu`; ห้ามเขียนทับ `~/pcb` บน ubuntu2; เว็บรันจาก `~/pcb-web`
- ทุกข้อความที่คนเห็นเป็นภาษาไทย
- ไม่ตกแต่งเว็บส่วนอื่นในแผนนี้ (ผู้ใช้ให้พักไว้ก่อน 17 ธ.ค.) ยกเว้นการเล่นขั้นตอนออกแบบที่ผู้ใช้ขอ (spec ข้อ 7)
- ต้องโหลดได้ทั้ง KiCad และ EasyEDA Standard (spec ข้อ 7)

## Review Focus

1. ประโยคที่มีตัวเลขสองตัวและหน่วยเดียวกัน เช่น "จ่าย 5V จากอะแดปเตอร์ 12V" ต้องได้ vout 5 และ vin 12 ไม่สลับกัน → test ในงานที่ 2
2. ตัวเลขแบบ "1k", "2.2k", "1 กิโลเฮิรตซ์", "500 มิลลิวินาที" ต้องแปลงเป็นหน่วยฐานถูก → test ในงานที่ 2
3. สเปกจากโมเดลที่มีช่องเกิน ช่องชนิดผิด (สตริงแทนตัวเลข) หรือ circuit ที่ไม่รู้จัก ต้องถูกปฏิเสธเป็นข้อความไทย ไม่ล้ม → test ในงานที่ 1 และ 8
4. ขอค่าที่ทำไม่ได้ (Vout เกิน Vin−3, 555 ความถี่ 1 MHz, gain 500) ต้องบอกเหตุผล ไม่ออกแบบต่อ → test ในงานที่ 1
5. ไฟล์ zip ที่โหลด ต้องมีชื่อไฟล์ ASCII และเปิดเป็นโปรเจกต์ได้ (มี `.kicad_pro` ชื่อเดียวกับ `.kicad_sch`) → test ในงานที่ 6

---

## โครงไฟล์

| ไฟล์ | หน้าที่ |
|---|---|
| `pcb_checker/design/__init__.py` | `parse(text)`, `build(spec)` รวมทุกขั้น |
| `pcb_checker/design/spec.py` | รายชื่อวงจร ช่อง ค่าเดา ช่วงที่รับ `check_spec` |
| `pcb_checker/design/rules.py` | กฎจับคำ ประโยค → สเปก |
| `pcb_checker/design/values.py` | เลือกค่าอุปกรณ์ต่อวงจร |
| `pcb_checker/design/templates.py` | แม่แบบ 6 วงจร: อุปกรณ์ ตำแหน่ง เส้นที่ประกาศ สายที่วาด |
| `pcb_checker/design/symbols.py` + `symbols.kicad_sym` | อ่านสัญลักษณ์ หาตำแหน่งปลายขา |
| `pcb_checker/design/kicad_out.py` | เขียน `.kicad_sch`, `.kicad_pro`, zip |
| `pcb_checker/design/svg.py` | วาด SVG จากแม่แบบเดียวกัน |
| `pcb_checker/llm_format.py` | prompt และตัวอ่านคำตอบงาน design |
| `web/app.py`, `web/static/*` | API และหน้าออกแบบ |
| `dataset/synth_design.py`, `dataset/build.py` | ข้อมูลเทรนงาน design |
| `train/evaluate.py`, `train/compare.py`, `train/run_all.sh` | วัดผลงาน design |
| `tests/test_design_*.py` | ทดสอบแต่ละส่วน |

---

### Task 1: สเปกและการตรวจสเปก

**Files:**
- Create: `pcb_checker/design/__init__.py` (ว่างไว้ก่อน), `pcb_checker/design/spec.py`
- Test: `tests/test_design_spec.py`

**Interfaces:**
- Produces:
  - `CIRCUITS: dict[str, dict]` คีย์คือชื่อวงจร ค่ามี `name` (ชื่อไทยตาราง spec ข้อ 4), `fields: tuple[str, ...]` (ตามลำดับในตาราง), `defaults: dict`
  - `check_spec(spec: dict) -> Checked` โดย `Checked(spec: dict, guessed: list[str], problem: str | None)`
    `spec` ที่คืนมีครบทุกช่อง (ช่องว่างเติมค่าเดา), `guessed` คือชื่อช่องที่เติมให้, `problem` เป็นข้อความไทยเมื่อใช้ไม่ได้

- [ ] **Step 1: เขียน test ที่ยังไม่ผ่าน**

```python
def test_fills_defaults_and_marks_them():
    c = check_spec({'circuit': '555_astable', 'freq_hz': 2, 'duty': None, 'supply_v': None})
    assert c.problem is None and c.spec['supply_v'] == 9 and c.spec['duty'] == 0.5
    assert set(c.guessed) == {'supply_v', 'duty'}

def test_lm317_vin_default_is_vout_plus_3():
    c = check_spec({'circuit': 'lm317', 'vout_v': 5})
    assert c.spec['vin_v'] == 8 and c.spec['load_a'] == 0.5

def test_out_of_range_is_refused_in_thai():
    assert 'Vin' in check_spec({'circuit': 'lm317', 'vout_v': 12, 'vin_v': 12}).problem
    assert check_spec({'circuit': '555_astable', 'freq_hz': 1e6}).problem
    assert check_spec({'circuit': 'opamp_noninv', 'gain': 500}).problem
    assert check_spec({'circuit': '555_pwm', 'load_a': 8}).problem

def test_bad_shapes_do_not_crash():
    assert check_spec({'circuit': 'radio'}).problem
    assert check_spec({'circuit': 'unknown'}).problem.startswith('ทำได้เฉพาะ')
    assert check_spec({'circuit': 'led', 'supply_v': 'เก้า'}).problem
    assert check_spec({'circuit': 'led', 'supply_v': 9, 'colour': 'red'}).problem  # ช่องที่ไม่รู้จัก
    assert check_spec([]).problem
```

- [ ] **Step 2: รัน test ต้องไม่ผ่าน**
Run: `.venv/Scripts/python.exe -m pytest tests/test_design_spec.py -q`
Expected: FAIL (ModuleNotFoundError)

- [ ] **Step 3: เขียน `spec.py`**
ช่วงค่าและค่าเดาตาม Global Constraints; LM317 ขอช่วง (`vout_min_v`+`vout_max_v`) ใช้แทน `vout_v` ได้ (ต้องมีอย่างใดอย่างหนึ่ง), opamp เช่นเดียวกันกับ `gain`/`gain_min`+`gain_max`
ข้อความ `unknown`: "ทำได้เฉพาะ 6 วงจร: " ตามด้วยชื่อไทยทั้ง 6 คั่นด้วย ", "
`color` รับ `red|yellow|green|blue|white`

- [ ] **Step 4: รัน test ต้องผ่าน** — คำสั่งเดิม, Expected: 4 passed

- [ ] **Step 5: Commit** `git add pcb_checker/design tests/test_design_spec.py && git commit -m "Design: circuit specs, defaults and limits"`

---

### Task 2: กฎจับคำ ประโยค → สเปก

**Files:**
- Create: `pcb_checker/design/rules.py`
- Test: `tests/test_design_rules.py`

**Interfaces:**
- Consumes: `CIRCUITS` (งานที่ 1)
- Produces: `parse_rules(text: str) -> dict` คืนสเปก (ช่องที่หาไม่เจอเป็น `None`) หรือ `{'circuit': 'unknown'}`

- [ ] **Step 1: เขียน test ที่ยังไม่ผ่าน** (parametrize ทุกแถว)

```python
CASES = [
    ('ไฟกะพริบ 2 ครั้งต่อวินาที ใช้ถ่าน 9V', {'circuit': '555_astable', 'freq_hz': 2, 'supply_v': 9}),
    ('วงจรกำเนิดความถี่ 1 kHz ไฟ 5 โวลต์', {'circuit': '555_astable', 'freq_hz': 1000, 'supply_v': 5}),
    ('กำเนิดความถี่ 2.2k Hz', {'circuit': '555_astable', 'freq_hz': 2200}),
    ('ตั้งเวลา 10 วินาที', {'circuit': '555_monostable', 'time_s': 10}),
    ('หน่วงเวลา 500 มิลลิวินาที ไฟ 12V', {'circuit': '555_monostable', 'time_s': 0.5, 'supply_v': 12}),
    ('ปรับความเร็วมอเตอร์ 12V 2A', {'circuit': '555_pwm', 'supply_v': 12, 'load_a': 2}),
    ('แหล่งจ่าย 5V จากอะแดปเตอร์ 12V', {'circuit': 'lm317', 'vout_v': 5, 'vin_v': 12}),
    ('ภาคจ่ายไฟปรับได้ 1.25 ถึง 12 โวลต์ จาก 15V', {'circuit': 'lm317', 'vout_min_v': 1.25, 'vout_max_v': 12, 'vin_v': 15}),
    ('ขยายสัญญาณเซนเซอร์ 20 เท่า', {'circuit': 'opamp_noninv', 'gain': 20}),
    ('ขยาย 1-11 เท่า ไฟ 12V', {'circuit': 'opamp_noninv', 'gain_min': 1, 'gain_max': 11, 'supply_v': 12}),
    ('ไฟ LED สีน้ำเงิน 20mA จาก 5V', {'circuit': 'led', 'color': 'blue', 'led_a': 0.02, 'supply_v': 5}),
    ('ทำวงจรวิทยุ FM', {'circuit': 'unknown'}),
]

@pytest.mark.parametrize('text,want', CASES)
def test_rules(text, want):
    got = parse_rules(text)
    assert got['circuit'] == want['circuit']
    for k, v in want.items():
        if k != 'circuit':
            assert got[k] == pytest.approx(v) if isinstance(v, float | int) else got[k] == v
```

- [ ] **Step 2: รัน test ต้องไม่ผ่าน** — `.venv/Scripts/python.exe -m pytest tests/test_design_rules.py -q`, Expected: FAIL
- [ ] **Step 3: เขียน `parse_rules`**
  เลือกวงจรจากคำสำคัญ (ลำดับ: มอเตอร์/PWM → LM317/แหล่งจ่าย/ภาคจ่ายไฟ → ขยาย/ออปแอมป์ → ตั้งเวลา/หน่วง → กะพริบ/ความถี่/Hz → LED)
  ตัวเลข+หน่วยด้วย regex เดียว รองรับคำนำหน้า k/M/m/µ และคำไทย (กิโล, มิลลิ, ไมโคร) หน่วย V/โวลต์, Hz/เฮิรตซ์, A/แอมป์, s/วินาที, "ครั้งต่อวินาที" = Hz, "เท่า"
  แรงดันสองค่าใน lm317: ค่าหลังคำ "จาก" หรือ "อะแดปเตอร์" เป็น `vin_v`; "X ถึง Y" / "X-Y" เป็นช่วง
- [ ] **Step 4: รัน test ต้องผ่าน** — Expected: 12 passed
- [ ] **Step 5: Commit** `git commit -m "Design: keyword rules from Thai sentences to specs"`

---

### Task 3: เลือกค่าอุปกรณ์

**Files:**
- Create: `pcb_checker/design/values.py`
- Test: `tests/test_design_values.py`

**Interfaces:**
- Consumes: `check_spec(...).spec` (งานที่ 1)
- Produces: `pick(spec: dict) -> Picked` โดย
  `Picked(values: dict[str, str], actual: dict[str, float], text: str, error: float | None, warn: bool)`
  - `values`: ref → ค่าที่พิมพ์บนอุปกรณ์ เช่น `{'R1': '1k', 'R2': '330k', 'C1': '1µF'}` (ใช้ `circuits.fmt` แล้วตัดหน่วย Ω)
  - `actual`: ค่าที่ได้จริงต่อช่องหลัก เช่น `{'freq_hz': 2.06, 'duty': 0.52}`; ช่วงใช้ `{'vout_min_v': .., 'vout_max_v': ..}`
  - `text`: ประโยคไทยเช่น "ขอ 2 Hz ได้ 2.06 Hz (+3%)", `error`: คลาดสัมพัทธ์ของช่องหลัก (None เมื่อเป็นช่วง ใช้ปลายที่คลาดมากสุดแทน), `warn = abs(error) > 0.10`
  - ชื่อ ref ต้องตรงกับแม่แบบงานที่ 4 (ตารางในงานที่ 4)

กฎเลือก (การตัดสินในแผน):
- 555 astable: ค้น Ra, Rb ใน E12 (Ra ≥ 1k), C ใน E6 หาคู่ที่คลาดจากความถี่ที่ขอน้อยสุด แล้วค่อยใกล้ duty ที่ขอ; duty ≤ 0.5 ให้ Ra = 1k
- 555 monostable: R ใน E12 (1k–1M) × C ใน E6
- 555 PWM: RV = 50k (แบบบอร์ด motor ของผู้ใช้), Ra = 1k; เลือก C จาก E6 ที่ได้ความถี่ใกล้สุด `f = 1.44/((Ra+RV)C)`; duty ≈ Ra/(Ra+RV) ถึง 100%
- LM317 ค่าเดียว: R2 ใน E12 ใกล้ `240·(Vout/1.25−1)`; ช่วง: R2 คงที่จาก E12 ใกล้ `240·(Vmin/1.25−1)` (ถ้า Vmin = 1.25 ไม่มี R2) + RV ขนาดที่ Vmax ใกล้ที่ขอที่สุดโดยไม่ต่ำกว่า
- ออปแอมป์: Rg = 10k, Rf จาก E12 ใกล้ `(gain−1)·Rg`; ถ้า Rf > 1M ให้ Rg = 1k; gain = 1 เป็นบัฟเฟอร์ไม่มี R; ช่วง: Rf = RV (+ R คงที่ถ้า gain_min > 1)
- LED: R = (Vs − Vf)/I ปัดขึ้นเป็น E12, บอกกำลังที่ R ต้องทน ปัดขึ้นเป็น 1/4, 1/2, 1, 2 W

- [ ] **Step 1: เขียน test ที่ยังไม่ผ่าน**

```python
def spec(**kw):
    return check_spec(kw).spec

def test_led_rounds_resistor_up():
    p = pick(spec(circuit='led', supply_v=9, led_a=0.01, color='red'))
    assert p.values['R1'] == '820' and p.actual['led_a'] == pytest.approx(7 / 820)

def test_lm317_fixed():
    p = pick(spec(circuit='lm317', vout_v=5, vin_v=12))
    assert p.values['R1'] == '240' and p.values['R2'] == '680' and p.actual['vout_v'] == pytest.approx(1.25 * (1 + 680 / 240))

def test_lm317_range_covers_request():
    p = pick(spec(circuit='lm317', vout_min_v=1.25, vout_max_v=12, vin_v=15))
    assert 'R2' not in p.values and p.actual['vout_min_v'] == pytest.approx(1.25) and p.actual['vout_max_v'] >= 12

def test_555_astable_close_and_ra_at_least_1k():
    p = pick(spec(circuit='555_astable', freq_hz=2))
    assert abs(p.error) < 0.03 and not p.warn and parse_value(p.values['R1'], 'ohm') >= 1000

def test_opamp_gain_11_uses_10k_100k():
    p = pick(spec(circuit='opamp_noninv', gain=11))
    assert (p.values['R1'], p.values['R2']) == ('10k', '100k') and p.actual['gain'] == 11

def test_far_result_warns():
    p = pick(spec(circuit='555_astable', freq_hz=0.1))  # ค่าใหญ่สุดที่ E12/E6 ทำได้ยังห่าง → ต้องเตือน ไม่เงียบ
    assert p.warn == (abs(p.error) > 0.10)
```

- [ ] **Step 2–4:** รันให้ไม่ผ่าน → เขียน `pick` → รันให้ผ่าน (`tests/test_design_values.py`, Expected: 6 passed)
- [ ] **Step 5: Commit** `git commit -m "Design: pick E12/E6 part values per circuit"`

---

### Task 4: สัญลักษณ์ และแม่แบบ 6 วงจร

**Files:**
- Create: `pcb_checker/design/symbols.kicad_sym` (ข้อความ `(symbol …)` ที่ตัดมาจาก `lib_symbols` ของไฟล์ผู้ใช้ + LED เขียนเอง), `pcb_checker/design/symbols.py`, `pcb_checker/design/templates.py`
- Test: `tests/test_design_templates.py`

**Interfaces:**
- Produces:
  - `symbols.load() -> dict[str, Symbol]` คีย์ `lib_id` เช่น `Timer:NE555P`; `Symbol(text: str, pins: dict[str, tuple[float, float]], units: int)` พิกัดปลายขาในหน่วย mm ของไลบรารี (แกน y ชี้ขึ้น)
  - `pin_at(sym: Symbol, number: str, at: tuple[float, float], rot: int) -> tuple[float, float]` ตำแหน่งปลายขาบนแผ่น schematic (แกน y ชี้ลง: กลับเครื่องหมาย y ของไลบรารีก่อนหมุน) ปัดทศนิยม 2 ตำแหน่ง
  - ลำดับใน `parts` และ `wires` คือลำดับที่หน้าเว็บเล่นตอนวาด (อ่านวงจรจากไฟเข้า → IC → ขาออก)
  - `Template(circuit, parts: list[Part], nets: dict[str, list[tuple[str, str]]], wires: list[list[tuple[float, float]]], labels: list[Label])`
    `Part(ref, lib_id, value, footprint, at, rot=0, unit=1)`; `Label(text, at, rot=0)`
  - `template(circuit: str, picked: Picked, spec: dict) -> Template` (ใส่ค่าจาก `picked.values`, ตัดอุปกรณ์ที่ `picked` ไม่มี เช่น R2 ของ LM317 แบบช่วง)
  - `drawn_nets(t: Template) -> list[set[tuple[str, str]]]` หาเส้นจากรูปทรง (union-find ปลายสาย ปลายขา จุดหักกลางสาย และป้ายชื่อเส้นชื่อเดียวกัน)
  - `net_pins(t: Template) -> dict[str, list[Pin]]` แปลง `t.nets` เป็นรูปแบบที่ `find_circuits`/`check_wiring` ใช้ (`Pin(ref, number, value, func)`; ใส่ `func` ตามชื่อขาในสัญลักษณ์)

แม่แบบ (ref ตายตัว ทุกวงจรมี J1 ขั้วต่อไฟเข้า ขา 1 = ไฟบวก ขา 2 = GND; ชื่อเส้นไฟเป็น `+{V:g}V` เพื่อให้ตัวคำนวณ LED อ่านแรงดันจากชื่อเส้นได้; กราวด์ใช้ `power:GNDREF` ชื่อเส้น `GND`):

| วงจร | อุปกรณ์ |
|---|---|
| 555_astable | U1 NE555P, R1 Ra (VCC–DIS), R2 Rb (DIS–THR), C1 (THR–GND, THR = TRIG), C2 10nF (CV–GND), RESET → VCC, R3 + D1 LED ที่ขา OUT |
| 555_monostable | เหมือนบน แต่ R1 (VCC–THR=DIS), J2 ขั้วต่อสัญญาณเริ่ม (TRIG, GND) + R2 10k ดึงขึ้น TRIG |
| 555_pwm | U1, R1 Ra (VCC–DIS), D1 1N4148 (A = DIS), D2 1N4148 (K = DIS), RV1 50k (ปลาย 3 = K ของ D1, ปลาย 1 = A ของ D2, แกน 2 = THR), C1, C2, R2 100 Ω OUT → เกต Q1 IRF740, R3 10k เกต–GND, J2 มอเตอร์ (1 = VCC, 2 = เดรน), D3 1N5822 (K = VCC, A = เดรน) |
| lm317 | J1 ไฟเข้า, C1 0.1µF ขาเข้า–GND, U1 LM317_TO-220, R1 240 (OUT–ADJ), R2 (ADJ–RV1 หรือ ADJ–GND), RV1 (ต่อแบบปรับค่า แกนต่อปลาย), C2 1µF ขาออก–GND, J2 ไฟออก |
| opamp_noninv | J1 ไฟ, J2 สัญญาณเข้า, J3 สัญญาณออก, U1 LM358 ชุด A + ชุดไฟ (unit 3), R1 Rg (− ถึง GND), R2 Rf หรือ RV1 (OUT ถึง −), C1 0.1µF V+–GND, ชุด B ปล่อยว่าง |
| led | J1, R1, D1 LED |

footprint: ใช้ชื่อที่ schematic ของผู้ใช้ตั้งไว้ถ้ามี ไม่มีให้ใช้ `Resistor_THT:R_Axial_DIN0207_L6.3mm_D2.5mm_P10.16mm_Horizontal`, `Capacitor_THT:C_Disc_D5.0mm_W2.5mm_P5.00mm`, `Package_DIP:DIP-8_W7.62mm`, `Package_TO_SOT_THT:TO-220-3_Vertical`, `Potentiometer_THT:Potentiometer_Bourns_3386P_Vertical`, `Diode_THT:D_DO-35_SOD27_P7.62mm_Horizontal`, `Diode_THT:D_DO-201AD_P15.24mm_Horizontal`, `LED_THT:LED_D5.0mm`, `TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-2_1x02_P5.00mm_Horizontal`
ทุกจุดบนตาราง 1.27 mm จัดแบบหนังสือเรียน: ไฟบนลงกราวด์ล่าง ซ้ายไปขวาตามทางสัญญาณ

- [ ] **Step 1: เขียน test ที่ยังไม่ผ่าน**

```python
ALL = ['555_astable', '555_monostable', '555_pwm', 'lm317', 'opamp_noninv', 'led']
SPECS = {'555_astable': {'freq_hz': 2}, '555_monostable': {'time_s': 10}, '555_pwm': {},
         'lm317': {'vout_min_v': 1.25, 'vout_max_v': 12, 'vin_v': 15}, 'opamp_noninv': {'gain_min': 1, 'gain_max': 11}, 'led': {}}

def made(circuit):
    s = check_spec({'circuit': circuit, **SPECS[circuit]}).spec
    return template(circuit, pick(s), s)

def test_symbols_from_user_files_are_complete():
    syms = load()
    assert {'Timer:NE555P', 'Regulator_Linear:LM317_TO-220', 'Amplifier_Operational:LM358', 'Device:R_US', 'Device:LED'} <= set(syms)
    assert set(syms['Timer:NE555P'].pins) == {str(i) for i in range(1, 9)}

@pytest.mark.parametrize('circuit', ALL)
def test_drawing_matches_declared_nets(circuit):
    t = made(circuit)
    declared = sorted(sorted(v) for v in t.nets.values())
    assert sorted(sorted(n) for n in drawn_nets(t) if len(n) > 1) == declared

@pytest.mark.parametrize('circuit', ALL)
def test_every_wire_end_touches_a_pin_or_wire(circuit):
    t = made(circuit)  # ไม่มีปลายสายลอย
    assert not dangling(t)

def test_pin_at_flips_library_y():
    s = load()['Device:R_US']
    assert pin_at(s, '1', (100, 100), 0)[1] < 100  # ขา 1 ของ R อยู่ด้านบนในไลบรารี ต้องอยู่ด้านบนบนแผ่นด้วย
```

(`dangling(t) -> list[tuple[float, float]]` อยู่ใน `templates.py` ด้วย)

- [ ] **Step 2–4:** รันให้ไม่ผ่าน → ตัดสัญลักษณ์จากไฟล์ผู้ใช้ด้วยสคริปต์ครั้งเดียว (ไม่ commit สคริปต์) เขียน LED เอง เขียนแม่แบบ → รันให้ผ่าน (Expected: 14 passed)
- [ ] **Step 5: Commit** `git commit -m "Design: symbols from the user's schematics and six circuit templates"`

---

### Task 5: ตรวจซ้ำด้วยตัวคำนวณเดิม

**Files:**
- Modify: `pcb_checker/design/__init__.py`
- Test: `tests/test_design_verify.py`

**Interfaces:**
- Consumes: `template`, `net_pins` (งานที่ 4), `pick` (งานที่ 3), `find_circuits`, `CircuitTable`, `check_wiring`, `parts.Table`
- Produces: `verify(t: Template, picked: Picked, spec: dict) -> Verified` โดย `Verified(ok: bool, text: str, advice: list[str])`
  - หา `Found` ของ U1 (วงจร led ใช้ D1) จาก `find_circuits(net_pins(t), roles, …)` โดย roles: เส้นที่ขึ้นต้น `+` เป็น power, `GND` เป็น ground ที่เหลือ signal
  - ค่าเดียว: `calc.value` ต้องคลาดจากค่าที่ `picked` บอก ≤ 0.5%; ช่วง: ปลายทั้งสองที่จัดรูปด้วย `fmt` ต้องอยู่ใน `calc.text`
  - LED: ตัวคำนวณเดิมคิด Vf 2.0 V เสมอ จึงเทียบกับกระแสที่คำนวณใหม่ด้วย Vf 2.0 (ค่าที่แสดงให้คนยังใช้ Vf ตามสี)
  - `advice` คือข้อความจาก `check_wiring` ต้องว่าง ถ้าไม่ว่าง `ok = False`

- [ ] **Step 1: เขียน test ที่ยังไม่ผ่าน**

```python
@pytest.mark.parametrize('circuit', ALL)   # ALL, SPECS, made จาก test งานที่ 4 (ย้ายไป tests/design_cases.py)
def test_checker_agrees_with_designer(circuit):
    s = check_spec({'circuit': circuit, **SPECS[circuit]}).spec
    v = verify(made(circuit), pick(s), s)
    assert v.ok, (v.text, v.advice)

def test_wrong_value_is_caught():
    s = check_spec({'circuit': '555_astable', 'freq_hz': 2}).spec
    p = pick(s)
    p.values['C1'] = '10µF'  # จงใจใส่ผิด
    assert not verify(template('555_astable', p, s), p, s).ok
```

- [ ] **Step 2–4:** รันให้ไม่ผ่าน → เขียน → รันให้ผ่าน (Expected: 7 passed) ถ้าตัวคำนวณเดิมอ่านวงจรของเราไม่ออก ให้แก้แม่แบบก่อน แก้ `circuits.py` เฉพาะเมื่อเป็นบั๊กจริงของตัวคำนวณ (ต้องมี test ของบั๊กนั้นใน `tests/test_circuits.py`)
- [ ] **Step 5:** รันชุดทดสอบทั้งหมด `.venv/Scripts/python.exe -m pytest -q` Expected: ผ่านทั้งหมด (รวม `test_old_tests_unchanged`)
- [ ] **Step 6: Commit** `git commit -m "Design: re-check every design with the existing calculators"`

---

### Task 6: เขียนไฟล์ KiCad

**Files:**
- Create: `pcb_checker/design/kicad_out.py`
- Test: `tests/test_design_kicad.py`

**Interfaces:**
- Consumes: `Template` (งานที่ 4), `symbols.load()`
- Produces: `write_sch(t: Template, title: str) -> str`, `project_zip(t: Template, stem: str, title: str) -> bytes` (มี `{stem}.kicad_sch`, `{stem}.kicad_pro` และ `{stem}.kicad_sym` ที่รวมสัญลักษณ์ที่ใช้ เพื่อให้ EasyEDA Std นำเข้าได้; `stem` เป็น ASCII เช่น `555-astable`)

รายละเอียด: หัวไฟล์ `(kicad_sch (version 20250114) (generator "pcb_checker") (generator_version "9.0") (uuid …) (paper "A4") (title_block (title …)) (lib_symbols …) …)`; อุปกรณ์แต่ละตัวมี `Reference`, `Value`, `Footprint`, `Datasheet`, `(instances (project "{stem}" (path "/{uuid แผ่น}" (reference …) (unit …))))`; สายเป็น `(wire (pts (xy …) (xy …)))` ทีละท่อน; จุดต่อ (`junction`) ใส่ทุกจุดที่มีสายมาเจอกัน 3 เส้นขึ้นไป; uuid สุ่มด้วย `uuid4`; `.kicad_pro` เป็น JSON ขั้นต่ำ `{"meta": {"filename": "{stem}.kicad_pro", "version": 1}}`

- [ ] **Step 1: เขียน test ที่ยังไม่ผ่าน**

```python
@pytest.mark.parametrize('circuit', ALL)
def test_schematic_is_well_formed(circuit):
    text = write_sch(made(circuit), 'ทดสอบ')
    tree = parse_sexpr(text)   # ตัวอ่าน S-expression เล็ก ๆ ใน test เอง; ต้องไม่ error และวงเล็บครบ
    assert tree[0] == 'kicad_sch' and ['version', '20250114'] in tree
    used = {p.lib_id for p in made(circuit).parts}
    assert used <= set(lib_symbol_names(tree))
    assert all(has_property(sym, 'Footprint') for sym in placed_symbols(tree))
    uuids = re.findall(r'\(uuid "([^"]+)"\)', text)
    assert len(uuids) == len(set(uuids))

def test_zip_opens_as_project():
    data = project_zip(made('led'), 'led', 'ไฟ LED')
    names = zipfile.ZipFile(io.BytesIO(data)).namelist()
    assert sorted(names) == ['led.kicad_pro', 'led.kicad_sch', 'led.kicad_sym'] and all(n.isascii() for n in names)
```

- [ ] **Step 2–4:** รันให้ไม่ผ่าน → เขียน → รันให้ผ่าน (Expected: 7 passed)
- [ ] **Step 5: ให้ผู้ใช้เปิดไฟล์จริง** สร้าง zip ทั้ง 6 วงจรไว้ที่ `วงจรเทส/ออกแบบ/` แล้ว **หยุดถามผู้ใช้** ให้เปิดใน KiCad 9 ของตัวเอง ดูว่าเปิดได้ หน้าตาเรียบร้อย กด ERC แล้วไม่มี error เรื่องสายไม่ต่อ และลองนำเข้าใน **EasyEDA Standard** (File → Import → KiCad) บันทึกผลใน ledger ถ้านำเข้าไม่ได้ ทำงานที่ 6b และขอไฟล์ตัวอย่าง schematic จาก EasyEDA Std ของผู้ใช้
- [ ] **Step 6: Commit** `git commit -m "Design: write KiCad 9 schematic and project zip"`

---

### Task 6b: ไฟล์ schematic ของ EasyEDA Standard (ทำเมื่อนำเข้าไฟล์ KiCad ไม่ได้เท่านั้น)

**Files:**
- Create: `pcb_checker/design/easyeda_out.py`
- Test: `tests/test_design_easyeda.py`

**Interfaces:**
- Consumes: `Template`, `net_pins` (งานที่ 4), ไฟล์ตัวอย่างที่ผู้ใช้ export จาก EasyEDA Std (เก็บที่ `tests/data/easyeda_sch_sample.json`)
- Produces: `write_easyeda_sch(t: Template, title: str) -> str` JSON `docType` schematic แบบในไฟล์ตัวอย่าง สัญลักษณ์วาดเอง (สี่เหลี่ยม IC มีชื่อขา, R/C/ไดโอด/LED/ตัวต้านทานปรับค่า/ขั้วต่อเป็นเส้นง่าย ๆ) ตำแหน่งตามแม่แบบ (1 mm = 10/2.54 หน่วย EasyEDA) ทุกขามีชื่อเส้น (net label) ตาม `t.nets` เพื่อให้การต่อถูกแน่นอนแม้สายจะไม่ตรงจุด

- [ ] **Step 1: เขียน test ที่ยังไม่ผ่าน**

```python
@pytest.mark.parametrize('circuit', ALL)
def test_easyeda_nets_match_template(circuit):
    t = made(circuit)
    doc = json.loads(write_easyeda_sch(t, 'ทดสอบ'))
    assert doc['head']['docType'] == '1' and easyeda_nets(doc) == {k: sorted(v) for k, v in t.nets.items()}
```
(`easyeda_nets` เป็นตัวอ่านเล็ก ๆ ใน test: อ่านชื่อเส้นของแต่ละขาจาก JSON)

- [ ] **Step 2–4:** รันให้ไม่ผ่าน → เขียน → รันให้ผ่าน
- [ ] **Step 5: หยุดให้ผู้ใช้เปิดใน EasyEDA Std** (File → Open → EasyEDA Source) ทั้ง 6 วงจร แล้วลอง "Convert to PCB" ต้องได้การต่อขาครบ
- [ ] **Step 6: Commit** `git commit -m "Design: EasyEDA Standard schematic output"`

---

### Task 7: รูป SVG

**Files:**
- Create: `pcb_checker/design/svg.py`
- Test: `tests/test_design_svg.py`

**Interfaces:**
- Consumes: `Template`, `symbols.load()`
- Produces: `render_svg(t: Template) -> str`
  วาดกราฟิกของสัญลักษณ์ (`polyline`, `rectangle`, `circle`, `arc` แบบ start/mid/end, เส้นขา) หมุนตาม `rot` วาดสาย จุดต่อ ป้ายชื่อเส้น และข้อความ ref + ค่าข้างอุปกรณ์
  `viewBox` ครอบทุกอย่างพร้อมขอบ 5 mm; ใช้ `class` (`wire`, `part`, `pin`, `label`, `ref`, `value`) ให้ CSS ตกแต่งทีหลัง ไม่ใส่สีตายตัว
  อุปกรณ์แต่ละตัวเป็น `<g class="part" data-step="N">` และสายแต่ละท่อนเป็น `<path class="wire" data-step="M">` โดย N, M เรียงตามลำดับใน `parts`/`wires` (สายต่อจากอุปกรณ์ตัวสุดท้าย) ให้หน้าเว็บเล่นทีละขั้น

- [ ] **Step 1: เขียน test ที่ยังไม่ผ่าน**

```python
@pytest.mark.parametrize('circuit', ALL)
def test_svg_has_every_part_and_wire(circuit):
    t = made(circuit)
    root = ElementTree.fromstring(render_svg(t))
    texts = [e.text for e in root.iter('{http://www.w3.org/2000/svg}text')]
    for p in t.parts:
        if not p.lib_id.startswith('power:'):
            assert p.ref in texts and p.value in texts
    wires = [e for e in root.iter() if e.get('class') == 'wire']
    assert len(wires) == sum(len(w) - 1 for w in t.wires)
    steps = [int(e.get('data-step')) for e in root.iter() if e.get('class') in ('part', 'wire')]
    assert steps == sorted(steps) and len(set(steps)) == len(steps)
```

- [ ] **Step 2–4:** รันให้ไม่ผ่าน → เขียน → รันให้ผ่าน (Expected: 6 passed) แล้วเปิด SVG ของทั้ง 6 วงจรในเบราว์เซอร์ดูด้วยตา (Browser pane) เทียบกับไฟล์ KiCad ที่ผู้ใช้เปิดในงานที่ 6
- [ ] **Step 5: Commit** `git commit -m "Design: draw the schematic as SVG"`

---

### Task 8: รวมขั้นตอน และเสียบโมเดล

**Files:**
- Modify: `pcb_checker/design/__init__.py`, `pcb_checker/llm_format.py`
- Test: `tests/test_design_pipeline.py`

**Interfaces:**
- Consumes: ทุกงานก่อนหน้า, `interpret.ask(messages, timeout=60)`
- Produces:
  - `llm_format.DESIGN_SYSTEM: str` (อธิบาย 6 วงจร ชื่อช่อง หน่วยฐาน และ `unknown`; ตอบ JSON บรรทัดเดียว), `design_messages(text) -> list[dict]`, `design_answer(spec: dict) -> str` (JSON ช่องตามลำดับ `CIRCUITS[c]['fields']`, `ensure_ascii=False`), `parse_design(text: str) -> dict | None` (ตัด `<think>` แบบ `parse_circuits`; ไม่ใช่ dict หรือไม่มี `circuit` คืน None)
  - `design.parse(text: str) -> tuple[dict, str]` คืน `(สเปก, 'model' | 'rules')`: ถามโมเดลก่อน ถ้า `ask` คืน None หรือ `parse_design` คืน None ใช้ `parse_rules`
  - `design.build(spec: dict) -> Design | str` คืนข้อความไทยเมื่อ `check_spec` มี `problem` ไม่งั้นคืน `Design(spec, guessed, picked, template, verified, svg, steps)`
    `steps: list[str]` คือบรรทัดคำนวณที่แสดงตอนเล่นขั้นที่ 2 เช่น `f = 1.44 / ((1k + 2×330k) × 1µF) = 2.18 Hz` (มาจาก `pick` ให้ `Picked` มีช่อง `steps` ด้วย); ถ้า `verified.ok` เป็น False ยังคืน Design แต่หน้าเว็บต้องไม่ให้โหลด

- [ ] **Step 1: เขียน test ที่ยังไม่ผ่าน**

```python
def test_falls_back_to_rules_without_model(monkeypatch):
    monkeypatch.setattr(interpret, 'ask', lambda m, timeout=60: None)
    spec, by = design.parse('ไฟกะพริบ 2 ครั้งต่อวินาที ใช้ถ่าน 9V')
    assert by == 'rules' and spec['circuit'] == '555_astable'

def test_uses_model_answer(monkeypatch):
    monkeypatch.setattr(interpret, 'ask', lambda m, timeout=60: '{"circuit": "led", "supply_v": 5, "led_a": null, "color": null}')
    assert design.parse('อะไรก็ได้') == ({'circuit': 'led', 'supply_v': 5, 'led_a': None, 'color': None}, 'model')

def test_model_garbage_falls_back(monkeypatch):
    monkeypatch.setattr(interpret, 'ask', lambda m, timeout=60: 'ไม่ทราบครับ')
    assert design.parse('ตั้งเวลา 10 วินาที')[1] == 'rules'

def test_build_end_to_end():
    d = design.build({'circuit': '555_astable', 'freq_hz': 2, 'supply_v': 9})
    assert d.verified.ok and '<svg' in d.svg and 'duty' in d.guessed

def test_build_refuses_bad_spec_in_thai():
    assert isinstance(design.build({'circuit': 'lm317', 'vout_v': 20, 'vin_v': 12}), str)

def test_design_answer_round_trip():
    s = {'circuit': 'lm317', 'vout_v': 5, 'vout_min_v': None, 'vout_max_v': None, 'vin_v': 12, 'load_a': None}
    assert parse_design(design_answer(s)) == s
```

- [ ] **Step 2–4:** รันให้ไม่ผ่าน → เขียน → รันให้ผ่าน (Expected: 6 passed) + รันชุดทั้งหมด
- [ ] **Step 5: Commit** `git commit -m "Design: parse with the model or rules, then build"`

---

### Task 9: หน้าเว็บออกแบบวงจร

**Files:**
- Modify: `web/app.py`, `web/static/index.html`, `web/static/app.js`, `web/static/style.css`
- Test: `tests/test_web_design.py`

**Interfaces:**
- Consumes: `design.parse`, `design.build`, `kicad_out.project_zip`
- Produces:
  - `POST /api/design/parse` body `{text: str (1–300 ตัวอักษร)}` → `{spec, by, guessed}`; `unknown` → 422 `{detail: "ทำได้เฉพาะ 6 วงจร: …"}`
  - `POST /api/design/build` body `{spec: dict}` → `{key, spec, guessed, values, actual, text, warn, ok, check, svg, parts: [[ref, value]]}`; สเปกใช้ไม่ได้ → 422 พร้อมข้อความไทย
  - `build` คืน `steps` เพิ่ม
  - `GET /api/design/{key}/download?format=kicad|easyeda` → zip ชื่อ `{stem}.zip` หรือ `{stem}-easyeda.json` (easyeda มีเฉพาะเมื่อทำงานที่ 6b; ถ้านำเข้าไฟล์ KiCad ได้ ปุ่ม EasyEDA ให้โหลด zip KiCad พร้อมคำอธิบายวิธีนำเข้า); ถ้า `ok` เป็น False → 409 "ตัวคำนวณตรวจซ้ำไม่ตรง ไม่ให้โหลด"; key หมดอายุ (1 ชั่วโมง เหมือนบอร์ด) → 404
  - เก็บ design ในหน่วยความจำแบบเดียวกับที่ `web/app.py` เก็บบอร์ด

หน้าเว็บ: หน้าแรกเพิ่มหัวข้อ "ออกแบบวงจรใหม่" ใต้ฟอร์มอัปโหลด หน้าตาตาม spec ข้อ 7
ช่องพิมพ์ + ตัวอย่างกดใส่ได้ 3 อัน → "AI เข้าใจว่า (โมเดล/กฎจับคำ)" เป็นฟอร์ม (เลือกวงจร + ช่องตัวเลขตาม `fields`, ช่องที่เดาให้มีป้าย "เดาให้") → ผล (ค่าที่ได้จริง, ✅/⚠ ตรวจซ้ำ, รูป SVG, รายการอุปกรณ์, ปุ่มโหลด) ใช้สไตล์ปุ่มและการ์ดที่มีอยู่แล้วใน `style.css`

**เล่นขั้นตอน** (spec ข้อ 7) หลังได้ผล: แถบ 5 ขั้นด้านข้างรูป ไฮไลต์ขั้นที่กำลังเล่น
1. ชิปสเปกขึ้นทีละช่อง 2. บรรทัด `steps` ขึ้นทีละบรรทัด 3. `.part` ตาม `data-step` ค่อย ๆ ปรากฏ 4. `.wire` วาดด้วย `stroke-dasharray`/`stroke-dashoffset` ทีละท่อน 5. ป้ายตรวจซ้ำ ✅/⚠
รวมราว 8–10 วินาที ปุ่ม "ข้าม" และ "เล่นอีกครั้ง"; `prefers-reduced-motion: reduce` แสดงผลเสร็จทันที

- [ ] **Step 1: เขียน test ที่ยังไม่ผ่าน** (ใช้ `TestClient` แบบ `tests/test_web.py`)

```python
def test_parse_then_build_then_download(client, monkeypatch):
    monkeypatch.setattr(interpret, 'ask', lambda m, timeout=60: None)
    r = client.post('/api/design/parse', json={'text': 'ไฟกะพริบ 2 ครั้งต่อวินาที ใช้ถ่าน 9V'}).json()
    assert r['by'] == 'rules' and r['spec']['circuit'] == '555_astable'
    b = client.post('/api/design/build', json={'spec': r['spec']}).json()
    assert b['ok'] and b['svg'].startswith('<svg')
    z = client.get(f"/api/design/{b['key']}/download")
    assert z.status_code == 200 and z.headers['content-type'] == 'application/zip'

def test_unknown_and_bad_spec_are_422_in_thai(client, monkeypatch):
    monkeypatch.setattr(interpret, 'ask', lambda m, timeout=60: None)
    assert client.post('/api/design/parse', json={'text': 'ทำวงจรวิทยุ FM'}).status_code == 422
    r = client.post('/api/design/build', json={'spec': {'circuit': 'lm317', 'vout_v': 20, 'vin_v': 12}})
    assert r.status_code == 422 and 'V' in r.json()['detail']

def test_unknown_key_is_404(client):
    assert client.get('/api/design/nope/download').status_code == 404
```

- [ ] **Step 2–4:** รันให้ไม่ผ่าน → เขียน → รันให้ผ่าน (Expected: 3 passed) + รันชุดทั้งหมด
- [ ] **Step 5: ลองในเบราว์เซอร์** เปิด `pcb-web-dev` (8010) พิมพ์ประโยคตัวอย่างทั้ง 6 วงจรและ "ทำวงจรวิทยุ FM" ดูการเล่นขั้นตอนจนจบ กดข้าม กดเล่นอีกครั้ง แก้ค่าในฟอร์มแล้วออกแบบใหม่ กดโหลดทั้งสองแบบ ดู console ต้องไม่มี error ถ่ายภาพหน้าจอเก็บไว้ให้ผู้ใช้ดู
- [ ] **Step 6: Commit** `git commit -m "Web: design a circuit from a sentence"`

---

### Task 10: ข้อมูลเทรนงาน design

**Files:**
- Create: `dataset/synth_design.py`
- Modify: `dataset/build.py`
- Create (ข้อมูล): `data/test_design.jsonl`; `data/design_human.txt` (ผู้ใช้กับเพื่อนเขียน) → `data/test_design_human.jsonl`
- Test: `tests/test_design_data.py`

**Interfaces:**
- Consumes: `design_messages`, `design_answer` (งานที่ 8), `CIRCUITS`
- Produces:
  - `SENTENCES: dict[str, list[str]]` แม่แบบประโยคต่อวงจร มีช่องว่างแบบ `{freq}`, `{supply}`; แต่ละวงจรอย่างน้อย 10 แบบ และ `unknown` อย่างน้อย 15 แบบ
  - `design_rows(rng, count: int, split: str) -> list[dict]` แถวรูปแบบ `{'task': 'design', 'source': 'synthetic', 'template': 'วงจร/ลำดับ', 'text', 'want': สเปก, 'messages': [system, user, assistant]}`
    `split='train'`/`'val'` ใช้แม่แบบลำดับคู่และคี่ที่หาร 5 ไม่ลงตัว, `'test'` ใช้เฉพาะแม่แบบลำดับที่หาร 5 ลงตัว (ไม่ซ้ำกับเทรน)
    unknown ราว 15%; สุ่มรูปเขียนตัวเลขและหน่วย (2 Hz / 2 เฮิรตซ์ / 2 ครั้งต่อวินาที, 12V / 12 โวลต์ / ถ่าน 12 โวลต์), ช่องว่างหาย, สะกดผิดเล็กน้อย
  - `build.py`: train +1,200, val +150 (rng `SEED + 4` แยก), เขียน `test_design.jsonl` 200 แถว; ไฟล์ทดสอบเดิมต้องไม่เปลี่ยน

ชุดคนเขียน: ขอผู้ใช้กับเพื่อนพิมพ์ประโยคละบรรทัดลง `data/design_human.txt` อย่างน้อย 40 ประโยค (ขอให้ครอบคลุมทั้ง 6 วงจร + ขอวงจรอื่นบ้าง) แล้วคนทำแผนเขียนสเปกที่ถูกให้ทุกประโยคลง `data/test_design_human.jsonl` แล้วให้ผู้ใช้ตรวจ
**ถ้าถึงงานนี้แล้วผู้ใช้ยังไม่มีประโยค** ให้คนทำแผนเขียนเอง 40 ประโยคด้วยสำนวนที่ไม่อยู่ใน `SENTENCES` และบันทึกใน README ผลการทดลองว่าชุดนี้ผู้พัฒนาเขียนเอง

- [ ] **Step 1: เขียน test ที่ยังไม่ผ่าน**

```python
def test_test_templates_never_used_in_training():
    rng = random.Random(1)
    train = {r['template'] for r in design_rows(rng, 2000, 'train')}
    test = {r['template'] for r in design_rows(rng, 500, 'test')}
    assert train and test and not train & test

def test_answers_match_want_and_pass_check_spec():
    for r in design_rows(random.Random(2), 300, 'train'):
        assert parse_design(r['messages'][2]['content']) == r['want']
        assert r['want']['circuit'] == 'unknown' or check_spec(r['want']).problem is None

def test_unknown_share_is_about_15_percent():
    rows = design_rows(random.Random(3), 1000, 'train')
    assert 0.10 < sum(r['want']['circuit'] == 'unknown' for r in rows) / 1000 < 0.20
```

- [ ] **Step 2–4:** รันให้ไม่ผ่าน → เขียน → รันให้ผ่าน
- [ ] **Step 5:** รัน `python -m dataset.build` แล้วรันชุดทั้งหมด Expected: `test_old_tests_unchanged` ผ่าน, พิมพ์จำนวนแถว design ใน train/val
- [ ] **Step 6: Commit** (รวม `data/train.jsonl`, `data/val.jsonl`, `data/test_design.jsonl`) `git commit -m "Dataset: sentence-to-spec task for circuit design"`

---

### Task 11: วัดผลงาน design

**Files:**
- Modify: `train/evaluate.py`, `train/compare.py`, `train/run_all.sh`, `train/README.md`
- Test: `tests/test_evaluate.py` (มีอยู่แล้ว เพิ่ม test)

**Interfaces:**
- Consumes: `parse_design`, `parse_rules`, `design_answer`
- Produces:
  - `design_scores(rows, specs: list[dict | None]) -> dict` คีย์ `valid_json`, `circuit` (เลือกวงจรถูก), `numbers` (ทุกช่องที่ `want` ไม่ใช่ null คลาดไม่เกิน 1% และช่องที่ `want` เป็น null ต้องตอบ null; คิดเฉพาะแถวที่เลือกวงจรถูกและไม่ใช่ unknown), `exact` (ทั้งก้อนถูก), `unknown_recall`
  - ตัวเลือกใหม่ `--rules` ใช้ได้กับงาน design เท่านั้น (`wrong_data` แจ้งเป็นไทยถ้าใช้ผิดงาน)
  - `design_table(results)` ใน `compare.py` แยกกลุ่มด้วยคีย์ `unknown_recall`
  - `run_all.sh` วัด `test_design.jsonl` และ `test_design_human.jsonl` ก่อน/หลังเทรน + `--rules`

- [ ] **Step 1: เขียน test ที่ยังไม่ผ่าน**

```python
def test_design_scores_counts_each_level():
    want = [{'circuit': 'led', 'supply_v': 5, 'led_a': None, 'color': None}, {'circuit': 'unknown'}]
    rows = [{'task': 'design', 'want': w} for w in want]
    got = [{'circuit': 'led', 'supply_v': 5.02, 'led_a': None, 'color': None}, None]
    s = design_scores(rows, got)
    assert s['valid_json'] == .5 and s['circuit'] == .5 and s['numbers'] == 1.0 and s['exact'] == .5 and s['unknown_recall'] == 0
```

- [ ] **Step 2–4:** รันให้ไม่ผ่าน → เขียน → รันให้ผ่าน แล้วลอง `python -m train.evaluate --rules --data data/test_design.jsonl --name rules-design` บนโน้ตบุ๊ก Expected: พิมพ์ตาราง และ `results/rules-design.json`
- [ ] **Step 5: Commit** `git commit -m "Evaluate the design task against keyword rules"`

---

### Task 12: เทรนรุ่น 3 และเปลี่ยนตัวที่รันบนเว็บ

**Files:**
- Modify: `train/README.md` (ตารางผลรุ่น 3), `dataset/build.py` (ถ้าต้องปรับสัดส่วน)

- [ ] **Step 1:** ดูว่า ubuntu2 ว่าง (`tmux ls`, `nvidia-smi`) ส่ง bundle ของ branch นี้ไป clone ใหม่ที่ `~/pcb-v3` (ห้ามแตะ `~/pcb`) ใช้ venv เดิมของ `~/pcb` ได้
- [ ] **Step 2:** รัน `bash train/run_all.sh qwen5` ในหน้าต่าง tmux ใหม่ชื่อ `train-v3` ใน session `claude` บอกผู้ใช้ชื่อหน้าต่าง
- [ ] **Step 3:** เทียบกับ `qwen3`: ทั้ง 4 งานเดิมลดลงไม่เกิน 2 จุด (ชื่อจริง 95.6, ไม่มีชื่อ 86.2, กระแสตรงขั้น 92.1, หมวดวงจร 89.3) ถ้าเกินปรับสัดส่วนแล้วเทรนใหม่ได้อีกไม่เกิน 2 รอบ (รวม 3) ถ้ายังไม่ผ่าน **หยุดถามผู้ใช้**
- [ ] **Step 4:** ทำ GGUF Q8 ตามวิธีเดียวกับรุ่น 2 ชื่อ `pcb-qwen3-1.7b-v3-q8_0.gguf` บันทึก sha256 ในตาราง README
- [ ] **Step 5: หยุดถามผู้ใช้** ก่อนเปลี่ยนโมเดลที่ `pcb-model` รันอยู่ (เว็บที่ใช้โชว์) แสดงตารางเทียบให้ดู
- [ ] **Step 6:** เมื่อผู้ใช้ตกลง เปลี่ยน `-m` ของหน้าต่าง `pcb-model` เป็นไฟล์ v3 และ (ถ้าผู้ใช้อนุญาตให้รวม branch แล้ว) อัปเดต `~/pcb-web` ด้วย bundle แล้วเริ่มหน้าต่าง `pcb-web` ใหม่ จากนั้นลองพิมพ์ประโยคบนเว็บ ubuntu2 ทั้ง 6 วงจร ต้องได้ `by: model`
- [ ] **Step 7: Commit** `git commit -m "Train v3 with the design task"`
