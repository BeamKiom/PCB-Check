# เดากระแสเส้นไฟ + ตรวจการต่อวงจรเบื้องต้น: แผนลงมือ

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** ผู้ใช้อัปโหลดบอร์ดแล้วได้ผลตรวจเส้นไฟทันทีโดยไม่ต้องกรอกกระแส และได้ข้อแนะนำเรื่องการต่อวงจรที่ผิดตามหลักทั่วไป

**Architecture:** ตารางอุปกรณ์ (`pcb_checker/parts.json`) เป็นทั้งตัวติดเฉลยของงานใหม่ `current` และตัวคุมคำตอบโมเดลตอนใช้งาน
โมเดลตัวเดิมเรียนงานที่ 3 ในการเทรนรอบเดียวกัน ตัวคำนวณเพิ่ม "รับได้กี่ A" และ "ช่วงแคบผิดปกติ"
กฎการต่อวงจร 4 ข้อใช้รายการขาจากไฟล์ออกแบบ (EasyEDA `.json` หรือ `.kicad_pcb`) ไม่ใช้โมเดล

**Tech Stack:** Python 3.12+, shapely, FastAPI, pytest, transformers/peft (ฝั่งเทรน), JS ล้วนฝั่งเว็บ

**Spec:** [docs/2026-12-15-current-guess-design.md](../2026-12-15-current-guess-design.md) (ต่อจาก [2026-12-13](../2026-12-13-pcb-checker-design.md))

## Global Constraints

- ขั้นกระแส: `LEVELS = (0.1, 0.3, 0.5, 1, 2, 3, 5, 10)` A ค่าที่ไม่ตรงขั้นปัด**ขึ้น** เกิน 10 ใช้ 10
- ตัวเลขทุกตัวบนหน้าจอมาจากตัวคำนวณหรือตาราง โมเดลเลือกได้แค่ขั้นกระแสกับ ref อุปกรณ์
- ทุกข้อความที่อิงกระแสที่เดาต้องมีคำว่า "คาดว่า" (แถวเส้นไฟ, ปัญหา, รายการที่ผ่าน)
- ปัญหาความกว้างที่อิงกระแสที่เดา, `narrow_spot`, และข้อแนะนำการต่อวงจร เป็นข้อความสำเร็จรูป ไม่ส่งให้โมเดลสรุป
- `data/test.jsonl` ต้องเหมือนเดิมทุกไบต์ งานใหม่ใช้ `data/test_current.jsonl` แยก
- `net_line` และ `nets_messages` ของงานเดิมห้ามเปลี่ยน
- ห้ามแก้หรือลบ PDF ในโฟลเดอร์ `Desktop\Deep` และไม่แตะเครื่อง `ssh ubuntu` (ของพี่ TA) ใช้ `ubuntu2` เท่านั้น
- ข้อความที่ผู้ใช้เห็นเป็นภาษาไทย เหมือนโค้ดเดิม
- ถ้าโมเดลไม่พร้อม ทุกอย่างต้องยังทำงานด้วยตารางอย่างเดียว

## Review Focus

1. ค่าอุปกรณ์มีตัวถังหรือคำต่อท้าย เช่น `L7805 (TO-220)`, `AMS1117-3.3 SOT-223`, `7805CV`: ต้องจับคู่ตารางได้ (ทดสอบใน Task 1)
2. ผู้ใช้แก้ค่าที่เดาแล้วกดตรวจ: ข้อความต้องไม่มีคำว่า "คาดว่า" และปัญหาต้องกลับไปผ่านโมเดลสรุปได้ (Task 9)
3. ส่ง Gerber อย่างเดียว: ไม่มีค่าเดา ไม่มีข้อแนะนำการต่อวงจร แต่ "รับได้กี่ A" ยังขึ้น และ "ไม่ได้ตรวจ" บอกเหตุผล (Task 9)
4. regulator ที่ไม่รู้ว่าขาไหนเป็นขาออก (ไม่มีชื่อขา และตัวถังไม่อยู่ในตาราง): ต้องข้าม ไม่เดาและไม่เตือน (Task 1, Task 7)
5. `.kicad_pcb` ที่ footprint หมุน 90°/180° หรืออยู่ด้านล่าง: ตำแหน่ง pad ต้องตรง Gerber (Task 8)

---

### Task 1: ตารางอุปกรณ์และกติกาประเมินกระแส

**Files:**
- Create: `pcb_checker/parts.json`, `pcb_checker/parts.py`, `tests/test_parts.py`
- Modify: `pcb_checker/easyeda.py` (เพิ่ม `func` ใน `Pin`)

**Interfaces:**
- Produces:
  - `Pin(ref, number, value, func='')` (frozen, order=True เหมือนเดิม เพิ่มฟิลด์ท้ายสุด)
  - `LEVELS: tuple[float, ...]`, `round_up(amps: float) -> float`
  - `Part` dataclass: `family: str, kind: str, amps: float, names: tuple[str, ...], test_only: tuple[str, ...], pins: dict[str, tuple[str, ...]], needs: tuple[str, ...], source: str`
    - `kind` ∈ `'source'` (ช่องต่อไฟ, USB, แบต, ฟิวส์), `'regulator'`, `'load'` (ไดรเวอร์มอเตอร์, รีเลย์, โมดูล, LED แบบมีวงจรในตัว), `'led'`, `'polar_cap'`
    - `pins`: หน้าที่ขา → เลขขาหรือชื่อขาที่นับเป็นหน้าที่นั้น เช่น `{'in': ('1', 'VI', 'IN', 'VIN'), 'out': ('3', 'VO', 'OUT'), 'gnd': ('2', 'GND')}` ขาที่ไม่อยู่ใน `pins` ถือว่าไม่รู้หน้าที่
  - `Table.load(path=..., hide_test_only=False) -> Table`; `Table.match(value: str) -> Part | None`
  - `Estimate` dataclass: `amps: float, by: tuple[str, ...]`
  - `pin_role(part: Part, pin: Pin) -> str | None` ดูชื่อขา (`func`) ก่อน แล้วจึงเลขขา
  - `estimate(pins: list[Pin], table: Table, complete=True, reg_load=None) -> Estimate | None` กติกาแบบผสมตาม spec 4.1
  - `estimate_board(nets: dict[str, list[Pin]], table) -> dict[str, Estimate | None]` ตามกระแสข้าม regulator (Task 5 ใช้ใน reconcile)

- [ ] **Step 1: เขียนตาราง** อย่างน้อยครอบคลุมรายการใน spec 4.2 ทุกตัว (78xx, 79xx, AMS1117, LM1117, LM317, LM2596/XL2596, MP1584, XL4015, USB-A/B/C/micro, DC jack, KF301/WJ2EDG/XH terminal, 18650/LiPo/JST, XT60, fuse, L298N, DRV8825, DRV8833, A4988, TB6612, ULN2003, SRD relay, LED, WS2812, ESP32 devkit, Arduino Nano, RPi Pico, servo, polar cap)
  ทุกตระกูลต้องมี `source` (URL datasheet) และ `amps` ปัดขึ้นเมื่อไม่แน่ใจ ตระกูลที่มีหลายชื่อให้ใส่ชื่อ 1–2 ชื่อใน `test_only` (เช่น `MC7805`, `L7805CV` ของตระกูล 78xx; `LM1117` ของ AMS1117)
  ชื่อที่ `dataset/synth.py` ใช้อยู่ต้องจับคู่ได้ทุกชื่อ

- [ ] **Step 2: เขียน test ที่ fail**

```python
def test_round_up():
    assert [round_up(x) for x in (0.05, 0.3, 0.31, 1.5, 4, 12)] == [0.1, 0.3, 0.5, 2, 5, 10]

@pytest.mark.parametrize('value', ['L7805 (TO-220)', '7805CV', 'LM7805', 'MC7805', 'ua7805'])
def test_match_78xx(value):
    assert T.match(value).family == '78xx'

def test_hide_test_only():
    assert Table.load(hide_test_only=True).match('MC7805') is None

def test_regulator_out_is_source_in_is_sink():
    out = [Pin('U2', '3', 'LM7805'), Pin('C2', '1', '100nF')]
    inp = [Pin('U2', '1', 'LM7805'), Pin('C1', '1', '470uF')]
    assert estimate(out, T) == Estimate(2, ('U2',))      # 1.5 A ปัดขึ้น
    assert estimate(inp, T) == Estimate(2, ('U2',))      # ขาเข้ากินเท่ากับที่จ่ายได้

def test_pin_name_wins_over_number():
    assert pin_role(T.match('LM7805'), Pin('U2', '1', 'LM7805', func='VO')) == 'out'

def test_several_sources_take_max():
    pins = [Pin('J1', '1', 'DC-005'), Pin('BT1', '1', '18650'), Pin('U2', '1', 'LM7805')]
    assert estimate(pins, T).amps == max(round_up(T.match('DC-005').amps), round_up(T.match('18650').amps))

def test_loads_add_up_when_no_source():
    pins = [Pin('U3', '4', 'L298N'), Pin('K1', '1', 'SRD-05VDC-SL-C')]
    want = round_up(T.match('L298N').amps + T.match('SRD-05VDC-SL-C').amps)
    assert estimate(pins, T) == Estimate(want, ('K1', 'U3'))

def test_unknown_parts_give_none():
    assert estimate([Pin('U1', '5', 'TL072'), Pin('R1', '1', '10k')], T) is None

def test_unknown_regulator_pin_is_skipped():
    assert estimate([Pin('U9', '7', 'LM7805')], T) is None
```

- [ ] **Step 3:** `pytest tests/test_parts.py -v` → FAIL (`ModuleNotFoundError: pcb_checker.parts`)
- [ ] **Step 4: เขียน `parts.py`** การจับคู่ชื่อ: ตัดวงเล็บและคำบอกตัวถังออก แล้วเทียบแบบไม่สนตัวพิมพ์ ชื่อในตารางเป็น regex ต่อตระกูล
  `by` เรียงตามตัวอักษร ขาของ `kind='load'` ที่ไม่ได้ระบุ `pins` ให้นับทุกขาที่อยู่บนเส้น
- [ ] **Step 5:** `pytest -q` → ผ่านทั้งหมด รวม test เดิม (`Pin` ยังสร้างแบบ 3 อาร์กิวเมนต์ได้)
- [ ] **Step 6: Commit** `git add pcb_checker/parts.* pcb_checker/easyeda.py tests/test_parts.py && git commit -m "Add parts table and current estimate rules"`

### Task 2: รูปแบบข้อความงาน `current`

**Files:**
- Modify: `pcb_checker/llm_format.py`
- Test: `tests/test_dataset.py`

**Interfaces:**
- Consumes: `Pin`, `Table.match`, `LEVELS` (Task 1)
- Produces:
  - `CURRENT_SYSTEM: str` บอกขั้นกระแสทั้ง 8 ขั้น รูปแบบ JSON และให้ตอบ `null` เมื่อไม่รู้
  - `visible_pins(pins: list[Pin], table: Table) -> list[Pin]` เรียง: อุปกรณ์ในตารางที่ kind เป็น source/regulator → อุปกรณ์อื่นในตาราง → อุปกรณ์อื่นที่ไม่ใช่ passive → passive แล้วตัดที่ `MAX_PINS`
  - `current_line(number: int, name: str | None, pins: list[Pin], table: Table) -> str` ใส่ชื่อขาเมื่อมี เช่น `U2.3 VO(LM7805)` ไม่มีชื่อขาเป็น `U2.3(LM7805)`
  - `current_messages(nets: list[tuple[str | None, list[Pin]]], table) -> list[dict]`
  - `current_answer(guesses: list[Estimate | None]) -> str` เช่น `{"1": {"amps": 2, "by": ["U2"]}, "2": {"amps": null}}`
  - `parse_currents(text: str, count: int) -> list[dict | None] | None` คืน None เมื่อ JSON เสีย จำนวนข้อไม่ครบ หรือ `amps` ไม่อยู่ใน `LEVELS` และไม่ใช่ null
    รายการในผลคือ `{'amps': float, 'by': tuple[str, ...]}` หรือ `None` (โมเดลตอบว่าไม่รู้)

- [ ] **Step 1: test ที่ fail**

```python
def test_visible_pins_put_sources_first():
    pins = [Pin(f'R{i}', '1', '10k') for i in range(9)] + [Pin('J1', '1', 'DC-005')]
    assert visible_pins(pins, T)[0].ref == 'J1' and len(visible_pins(pins, T)) == MAX_PINS

def test_current_line_shows_pin_name():
    assert 'U2.3 VO(LM7805)' in current_line(1, 'VCC', [Pin('U2', '3', 'LM7805', 'VO')], T)

def test_current_answer_roundtrip():
    text = current_answer([Estimate(2, ('U2',)), None])
    assert parse_currents(text, 2) == [{'amps': 2, 'by': ('U2',)}, None]

@pytest.mark.parametrize('text', ['{"1": {"amps": 1.5, "by": []}}', '{"1": {"amps": 2}}', 'ไม่รู้', '{"1": {"amps": 2, "by": ["U1"]}, "2": null}'])
def test_parse_currents_rejects(text):
    assert parse_currents(text, 1) is None

def test_old_task_format_unchanged():
    assert nets_messages([('VCC', [('U1', '1', 'X')])])[1]['content'] == '1. VCC: U1.1(X)'
```

- [ ] **Step 2:** รัน → FAIL
- [ ] **Step 3:** เขียนฟังก์ชันใน `llm_format.py` ไว้ข้างงานเดิม (ไฟล์เดียวกันเพราะใช้ทั้งตอนสร้างชุดข้อมูล วัดผล และใช้งานจริง)
- [ ] **Step 4:** `pytest -q` → ผ่าน
- [ ] **Step 5: Commit** `"Add message format for the current task"`

### Task 3: ชุดข้อมูลงาน `current`

**Files:**
- Create: `dataset/currents.py`, `tests/test_currents_data.py`
- Modify: `dataset/build.py` (`main` เรียกงานใหม่), `data/train.jsonl`, `data/val.jsonl`, สร้าง `data/test_current.jsonl`

**Interfaces:**
- Consumes: `estimate`, `Table`, `visible_pins`, `current_messages`, `current_answer` (Task 1–2), `make_board` (`dataset/synth.py`), `labelled`, `group_boards`, `split_groups`, `load_boards` (`dataset/build.py`)
- Produces:
  - `current_rows(boards, rng, table) -> dict[str, list[dict]]` คีย์ `train`, `val`, `test`
  - แถวหนึ่ง: `{'task': 'current', 'source', 'names', 'want': [{'amps', 'by'} | None], 'unseen': [bool], 'pins': [[ref, number, value, func]] ต่อเส้น, 'messages'}`
    `pins` เก็บเฉพาะขาที่โมเดลเห็น (ผลของ `visible_pins`) เรียงตามที่แสดง
    `unseen[i]` = เส้นนั้นมีชื่อรุ่นจาก `test_only`

**กติกา:**
- เฉลย = `label(pins, table)` = `estimate(visible_pins(pins), table, complete=...)` ใช้ตารางเต็ม จากขาที่โมเดลเห็นเท่านั้น (complete=False เมื่อขาที่ซ่อนมีอุปกรณ์ไม่รู้จัก) — Ruling 15 ธ.ค.: กติกาแบบผสม ดู spec 4.1
- เฉพาะเส้นที่ `labelled()` ติดว่า `power` และเส้น power ของ `make_board`
- บอร์ดจริงแบ่ง train/val/test ด้วย `split_groups` ชุดเดิม จึงไม่มีบอร์ดข้ามชุด
- บอร์ดจริงครึ่งหนึ่งของแถวลบ `func` ออก ให้โมเดลชินกับไฟล์ที่ไม่มีชื่อขา (แบบ EasyEDA)
- ในแถว train/val ชื่อรุ่นใน `test_only` ต้องถูกแทนด้วยชื่ออื่นของตระกูลเดียวกัน ส่วนใน test ให้แทนชื่อรุ่นของบอร์ดสังเคราะห์ด้วยชื่อ `test_only` ราวครึ่งหนึ่ง
- บอร์ดสังเคราะห์: train 600, val 60, test 120 บอร์ด ใช้ `random.Random(SEED + 1)` แยกจาก rng ของงานเดิม
- สุ่มลดเส้น `null` ให้แต่ละชุดมี `null` 15–25%
- `main` เขียนงานเดิมเหมือนเดิมทุกอย่าง แล้วต่อแถวงานใหม่ท้าย train/val และเขียน `test_current.jsonl` ด้วยกติกาห้ามเขียนทับแบบเดียวกับ `test.jsonl`

- [ ] **Step 1: test ที่ fail**

```python
def test_old_test_file_unchanged(built):
    assert (DATA / 'test.jsonl').read_text(encoding='utf-8') == built['old_test_text']

def test_null_share(built):
    for rows in built['current'].values():
        nets = [w for r in rows for w in r['want']]
        assert .15 <= sum(w is None for w in nets) / len(nets) <= .25

def test_test_only_names_stay_out_of_train(built):
    hidden = {n.lower() for p in T.parts for n in p.test_only}
    for r in built['current']['train'] + built['current']['val']:
        assert not any(v.lower() in hidden for pins in r['pins'] for _, _, v, _ in pins)

def test_test_has_seen_and_unseen(built):
    flags = [u for r in built['current']['test'] for u in r['unseen']]
    assert 0 < sum(flags) < len(flags)

def test_label_uses_visible_pins_only(built):
    for r in built['current']['train'][:200]:
        for pins, want in zip(r['pins'], r['want']):
            assert want is None or set(want['by']) <= {p[0] for p in pins[:MAX_PINS]}
```
  fixture `built` (scope module): `old_test_text` = `build(load_boards())['test']` เขียนเป็นข้อความแบบเดียวกับ `main`
  และ `current` = `current_rows(load_boards(), random.Random(SEED + 1), Table.load())` ไม่เขียนไฟล์จริง
  ใน test_wiring ให้ `P = Pin` และทุกไฟล์ test ใช้ `T = Table.load()`

- [ ] **Step 2:** รัน → FAIL
- [ ] **Step 3:** เขียน `dataset/currents.py` และแก้ `build.main`
- [ ] **Step 4:** `pytest -q` → ผ่าน แล้วรัน `python -m dataset.build` ต้องไม่ error และพิมพ์จำนวนแถวงาน `current` ของทุกชุด (เป้า 800–1,200 แถว train) และ `git diff --stat data/test.jsonl` ต้องว่าง
- [ ] **Step 5:** สร้าง `data/test_current_review.csv` จากแถว test 60 เส้นแรกที่มีชื่อรุ่นจริง (คอลัมน์: บอร์ด, เส้น, ขาที่เห็น, เฉลย, ถูกไหม) ให้ผู้ใช้ตรวจด้วยตา **หยุดรอผู้ใช้ตรวจ** ถ้ามีเฉลยผิด แก้ตารางแล้วสร้างใหม่ก่อนไป Task 4
- [ ] **Step 6: Commit** `"Add current-guess dataset"` รวมไฟล์ใน `data/`

### Task 4: วัดผลงาน `current`

**Files:**
- Modify: `train/evaluate.py`, `train/compare.py`, `train/run_all.sh`, `train/README.md`
- Test: `tests/test_evaluate.py`

**Interfaces:**
- Consumes: `parse_currents`, `estimate`, `Table.load(hide_test_only=True)`, `LEVELS`
- Produces:
  - `current_scores(rows, answers: list[list[dict | None] | None]) -> dict` คีย์: `nets, valid_json, exact, within_one, under, null_precision, null_recall, by_on_net` และ `seen`/`unseen` ที่มีคีย์ชุดเดียวกัน
    - `within_one`: ห่างกันไม่เกิน 1 ขั้นใน `LEVELS`
    - `under`: สัดส่วนที่ตอบต่ำกว่าเฉลย ในเส้นที่ทั้งเฉลยและคำตอบไม่เป็น null
    - `by_on_net`: สัดส่วนคำตอบที่ทุก ref ใน `by` อยู่ในขาที่โมเดลเห็น
  - `table_answers(rows) -> list[str]` ตัวเทียบ "ตารางอย่างเดียว" ใช้ตารางที่ซ่อน `test_only`
  - CLI: `python -m train.evaluate --table --data data/test_current.jsonl --name table-current`

- [ ] **Step 1: test ที่ fail**

```python
def test_current_scores_counts_under_and_within_one():
    rows = [{'want': [{'amps': 2, 'by': ('U2',)}, {'amps': 1, 'by': ('J1',)}, None], 'unseen': [False, True, False],
             'pins': [[['U2', '3', 'LM7805', '']], [['J1', '1', 'X', '']], [['R1', '1', '10k', '']]]}]
    got = current_scores(rows, [[{'amps': 1, 'by': ('U2',)}, {'amps': 1, 'by': ('Q9',)}, None]])
    assert got['exact'] == 2 / 3 and got['within_one'] == 1 and got['under'] == .5
    assert got['by_on_net'] == .5 and got['unseen']['nets'] == 1

def test_table_baseline_hides_test_only():
    row = {'messages': current_messages([('VCC', [Pin('U2', '3', 'MC7805')])], T), 'pins': [[['U2', '3', 'MC7805', '']]]}
    assert parse_currents(table_answers([row])[0], 1) == [None]
```

- [ ] **Step 2:** รัน → FAIL
- [ ] **Step 3:** เขียน `--data` เลือกงานจาก `task` ของแถว ใน `compare.py` เพิ่มตารางที่สอง (วิธี | ตรงขั้น | ห่าง ≤1 ขั้น | ตอบต่ำเกิน | ไม่เคยเห็น: ห่าง ≤1 ขั้น | `by` ถูก | JSON ถูก)
  ใน `run_all.sh` วัด `test_current.jsonl` ทั้งก่อนและหลังเทรน (ชื่อ `$name-before-current`, `$name-after-current`) และ `--table` ครั้งเดียว
- [ ] **Step 4:** `pytest -q` → ผ่าน และ `python -m train.evaluate --table --data data/test_current.jsonl` พิมพ์ตารางได้โดยไม่ใช้ GPU
- [ ] **Step 5:** แก้ `train/README.md` หัวข้อ 3–4 ให้มีคำสั่งใหม่ และใช้ `ubuntu2` แทน `USER@HOST`
- [ ] **Step 6: Commit** `"Evaluate the current task against the table baseline"`

### Task 5: ใช้งานจริง: ถามโมเดลแล้วตรวจกับตาราง

**Files:**
- Create: `pcb_checker/currents.py`, `tests/test_currents.py`
- Modify: `pcb_checker/interpret.py`

**Interfaces:**
- Consumes: `estimate`, `Table`, `parse_currents`, `current_messages`, `visible_pins`, `round_up`, `LEVELS`
- Produces:
  - `Guess` dataclass: `amps: float | None, by: tuple[str, ...], sure: bool, source: str | None` (`'model'`, `'table'` หรือ None)
  - `reconcile(answer: dict | None | str, pins: list[Pin], table: Table) -> Guess` ทำตาม spec 4.3 ข้อ 2–6
    `answer='invalid'` แทนคำตอบที่ผิดรูปแบบหรือโมเดลไม่พร้อม
  - `interpret.guess_currents(nets: list[tuple[str, list[Pin]]], table: Table) -> dict[str, Guess]` ถามโมเดลครั้งละ `BATCH` เส้น เรียกไม่ติดครั้งเดียวก็เลิก (แบบ `net_roles`)
  - `ground_guess(guesses: dict[str, Guess]) -> Guess` ค่ามากสุดของเส้นไฟ `by=()` `sure` = ทุกเส้นที่ใช้ sure

- [ ] **Step 1: test ที่ fail** (ตาราง 78xx = 1.5 A → ขั้น 2)

```python
OUT = [Pin('U2', '3', 'LM7805'), Pin('C2', '1', '100nF')]

@pytest.mark.parametrize('answer, want', [
    ('invalid', Guess(2, ('U2',), True, 'table')),
    ({'amps': 2, 'by': ('Q7',)}, Guess(2, ('U2',), True, 'table')),       # by ไม่อยู่บนเส้น
    ({'amps': 5, 'by': ('U2',)}, Guess(2, ('U2',), False, 'table')),      # เดาเกินตาราง
    ({'amps': 0.5, 'by': ('U2',)}, Guess(2, ('U2',), False, 'table')),    # ต่ำกว่าเกิน 1 ขั้น
    ({'amps': 1, 'by': ('U2',)}, Guess(1, ('U2',), True, 'model')),       # ต่ำกว่า 1 ขั้น ยอมรับ
    (None, Guess(2, ('U2',), True, 'table')),
])
def test_reconcile(answer, want):
    assert reconcile(answer, OUT, T) == want

def test_unknown_everywhere_gives_no_guess():
    assert reconcile(None, [Pin('U1', '1', 'TL072')], T) == Guess(None, (), False, None)

def test_model_used_for_unknown_part():
    assert reconcile({'amps': 1, 'by': ('U1',)}, [Pin('U1', '1', 'XYZ123')], T) == Guess(1, ('U1',), True, 'model')

def test_guess_currents_falls_back_without_model(monkeypatch):
    monkeypatch.delenv('PCB_MODEL_URL', raising=False)
    assert guess_currents([('VCC', OUT)], T)['VCC'].source == 'table'
```

- [ ] **Step 2:** รัน → FAIL
- [ ] **Step 3:** เขียนโค้ด
- [ ] **Step 4:** `pytest -q` → ผ่าน
- [ ] **Step 5: Commit** `"Reconcile model current guesses with the parts table"`

### Task 6: รับได้กี่ A และช่วงแคบผิดปกติ

**Files:**
- Modify: `pcb_checker/rules.py`, `pcb_checker/limits.json`
- Test: `tests/test_rules.py`

**Interfaces:**
- Produces:
  - `max_current(width: float, limits: Limits) -> float` สูตรกลับของ `required_width` (`required_width(max_current(w)) ≈ w`)
  - `capacity(board, net: str, limits) -> tuple[float, float] | None` คืน (ความกว้างแคบสุด mm, A ที่รับได้) ใช้เฉพาะ trace ที่ `center.length >= min_narrow_length_mm` ไม่มี trace คืน None
  - `limits.json` เพิ่ม `"narrow_ratio": 0.5`; `Limits` เพิ่มฟิลด์ `narrow_ratio: float`
  - `check_board(board, currents, limits, guessed=frozenset(), rails=())`
    - `guessed`: ชื่อเส้นที่กระแสมาจากการเดา ข้อความ `power_width` ทั้งปัญหาและที่ผ่านขึ้นต้นว่า `คาดว่า ` และใช้ `amps` แบบ `~2 A`
    - `rails`: ชื่อเส้นไฟและกราวด์ที่ใช้ตรวจ `narrow_spot`
    - `Issue` เพิ่มฟิลด์ `guessed: bool = False`
  - กฎ `narrow_spot`: ต่อเส้นและต่อชั้น ความกว้างหลัก = ค่ามัธยฐานของความกว้าง trace ถ่วงด้วยความยาว trace ที่แคบกว่า `narrow_ratio × ความกว้างหลัก` และยาว ≥ `min_narrow_length_mm` เป็น Issue `rule='narrow_spot'`, `measured`=ความกว้าง, `required`=ความกว้างหลัก ข้อความ `"{net} {ชั้น} มีช่วงแคบ {w:.2f} mm ขณะที่ส่วนใหญ่กว้าง {main:.2f} mm"`

- [ ] **Step 1: test ที่ fail**

```python
def test_max_current_inverts_required_width():
    for w in (0.25, 0.8, 2.0):
        assert required_width(max_current(w, L), L) == pytest.approx(w, rel=1e-6)
    assert max_current(2.0, L) == pytest.approx(4.0, abs=0.5)   # ตัวเลขที่บอกผู้ใช้ไปแล้วกับบอร์ด Power-Supply

def test_narrow_spot_found(board_with_neck):          # เส้น 2 mm มีคอ 0.4 mm ยาว 3 mm
    r = check_board(board_with_neck, {}, L, rails=('VIN',))
    assert [i.rule for i in r.issues] == ['narrow_spot']

def test_short_neck_ignored(board_with_short_neck):  # คอยาว 0.5 mm
    assert not check_board(board_with_short_neck, {}, L, rails=('VIN',)).issues

def test_guessed_text_says_expected(board_thin_vin):
    r = check_board(board_thin_vin, {'VIN': 2}, L, guessed={'VIN'})
    assert r.issues[0].guessed and r.issues[0].text.startswith('คาดว่า')

@pytest.mark.parametrize('zip_name', SAMPLE_ZIPS)
def test_samples_have_no_narrow_spot(zip_name):    # บอร์ดตัวอย่างที่ถูกต้องใน samples/
    board = read_board(zip_name)
    rails = tuple(n for n in board.net_names if keyword_rule(n) != 'signal')
    assert not [i for i in check_board(board, {}, L, rails=rails).issues if i.rule == 'narrow_spot']
```
  ถ้า test บอร์ดตัวอย่างไม่ผ่านเพราะ `narrow_ratio` เข้มไป ให้ปรับค่าใน `limits.json` แล้วบันทึกเหตุผลใน commit อย่าตัด test

- [ ] **Step 2:** รัน → FAIL
- [ ] **Step 3:** เขียนโค้ด
- [ ] **Step 4:** `pytest -q` → ผ่าน
- [ ] **Step 5: Commit** `"Show carrying capacity and warn about narrow spots on rails"`

### Task 7: ตรวจการต่อวงจร 4 ข้อ

**Files:**
- Create: `pcb_checker/wiring.py`, `tests/test_wiring.py`, `tools/wiring_review.py`
- Modify: `pcb_checker/easyeda.py` (`Design.boxes`, `apply_design` ใส่ `board.part_boxes`), `pcb_checker/board.py` (`part_boxes = {}` ใน `__init__`)

**Interfaces:**
- Consumes: `Table`, `pin_role` (Task 1)
- Produces:
  - `Design.boxes: dict[str, tuple[float, float, float, float]]` กรอบของ pad ทุกขาของแต่ละ ref (พิกัดไฟล์ออกแบบ) `apply_design` เลื่อนด้วย offset เดียวกับชื่อเส้น แล้วเก็บที่ `board.part_boxes`
  - `Advice` dataclass: `rule: str, refs: tuple[str, ...], boxes: list, text: str`
  - `check_wiring(net_pins: dict[str, list[Pin]], roles: dict[str, str], table: Table, boxes: dict) -> tuple[list[Advice], list[str]]` คืน (ข้อแนะนำ, เรื่องที่ไม่ได้ตรวจพร้อมเหตุผล)
  - กฎตาม spec 4.7: `reg_caps`, `reg_pins`, `led_no_r`, `cap_polarity` กราวด์ = เส้นที่ `roles` เป็น `ground` เส้นไฟ = `power`
    ตัวเก็บประจุ = ref ขึ้นต้นด้วย `C` ตัวต้านทาน = `R` ขาที่ `pin_role` คืน None ทำให้ข้ามกฎของอุปกรณ์ตัวนั้น แล้วใส่ใน "ไม่ได้ตรวจ"
  - ข้อความ: `reg_caps` = `"{ref} ({value}) ไม่มีตัวเก็บประจุลงกราวด์ที่ขา{เข้า/ออก} datasheet แนะนำให้ใส่"` กฎอื่นเขียนสั้นแบบเดียวกัน บอก ref, ปัญหา, วิธีแก้

- [ ] **Step 1: test ที่ fail** สร้าง `net_pins` ด้วยมือ

```python
GOOD = {'VIN': [P('J1', '1', 'DC-005'), P('U2', '1', 'LM7805'), P('C1', '1', '470uF')],
        '+5V': [P('U2', '3', 'LM7805'), P('C2', '1', '100nF'), P('R1', '1', '1k')],
        'LED_A': [P('R1', '2', '1k'), P('D1', '2', 'LED-RED')],
        'GND': [P('J1', '2', 'DC-005'), P('U2', '2', 'LM7805'), P('C1', '2', '470uF'), P('C2', '2', '100nF'), P('D1', '1', 'LED-RED')]}
ROLES = {'VIN': 'power', '+5V': 'power', 'LED_A': 'signal', 'GND': 'ground'}

def test_good_board_has_no_advice():
    assert check_wiring(GOOD, ROLES, T, {})[0] == []

def test_missing_output_cap():
    bad = {**GOOD, '+5V': [p for p in GOOD['+5V'] if p.ref != 'C2']}
    assert [(a.rule, a.refs) for a in check_wiring(bad, ROLES, T, {})[0]] == [('reg_caps', ('U2',))]

def test_regulator_gnd_not_on_ground():
    bad = {k: [p for p in v if not (p.ref == 'U2' and p.number == '2')] for k, v in GOOD.items()} | {'X': [P('U2', '2', 'LM7805')]}
    assert 'reg_pins' in [a.rule for a in check_wiring(bad, ROLES | {'X': 'signal'}, T, {})[0]]

def test_led_straight_to_rail():
    bad = {**GOOD, '+5V': GOOD['+5V'] + [P('D1', '2', 'LED-RED')]}
    del bad['LED_A']
    assert 'led_no_r' in [a.rule for a in check_wiring(bad, ROLES, T, {})[0]]

def test_ws2812_is_not_led_rule():
    nets = {'+5V': [P('D5', '1', 'WS2812B')], 'GND': [P('D5', '3', 'WS2812B')]}
    assert check_wiring(nets, {'+5V': 'power', 'GND': 'ground'}, T, {})[0] == []

def test_reversed_polar_cap():
    nets = {'+12V': [P('C9', '2', '100uF/25V')], 'GND': [P('C9', '1', '100uF/25V')]}
    assert [a.rule for a in check_wiring(nets, {'+12V': 'power', 'GND': 'ground'}, T, {})[0]] == ['cap_polarity']

def test_unknown_pin_is_skipped_not_warned():
    nets = {'VIN': [P('U9', '7', 'LM7805')], 'GND': []}
    advice, skipped = check_wiring(nets, {'VIN': 'power', 'GND': 'ground'}, T, {})
    assert advice == [] and any('U9' in s for s in skipped)
```

- [ ] **Step 2:** รัน → FAIL
- [ ] **Step 3:** เขียนโค้ด
- [ ] **Step 4:** `pytest -q` → ผ่าน
- [ ] **Step 5: ตรวจการเตือนผิด** `tools/wiring_review.py` รันกฎกับบอร์ดจริงทุกบอร์ดใน `data/boards.json.gz` (roles จาก `dataset.labels.label` ถ้า None ใช้ `keyword_rule`) และบอร์ดใน `samples/` ที่มีไฟล์ออกแบบ
  แล้วเขียน `results/wiring_review.md` (กฎ, บอร์ด, ref, ข้อความ) ไล่อ่านทุกบรรทัด กฎไหนเตือนผิดเกิน 1 ใน 5 ของคำเตือน ให้ใส่ชื่อกฎใน `limits.json` คีย์ `"wiring_off": []` แล้ว `check_wiring` ต้องข้ามกฎนั้น พร้อมเขียนเหตุผลใน commit
- [ ] **Step 6: Commit** `"Add four basic wiring checks"` รวม `results/wiring_review.md`

### Task 8: อ่านไฟล์ `.kicad_pcb`

**Files:**
- Create: `pcb_checker/kicad.py`, `tests/test_kicad.py`
- Modify: `dataset/kicad_nets.py` (import `parse` จาก `pcb_checker.kicad` ไม่ให้มีสองชุด)

**Interfaces:**
- Consumes: `Design`, `Pin`, `DesignReadError`, `apply_design` (`pcb_checker/easyeda.py`)
- Produces: `read_kicad(path) -> Design` มี `pins` (พร้อม `func`), `anchors` (จุดกลาง pad และ via), `marks` (pad และกึ่งกลาง segment พร้อมชั้นและชื่อเส้น), `boxes`
  - ตำแหน่ง pad: footprint `(at X Y R)` pad `(at px py ...)` → `x = X + px·cos R + py·sin R`, `y = Y − px·sin R + py·cos R` (R เป็นองศา) แล้วกลับแกน y เป็น `-y` ให้ตรง Gerber
  - ชั้น: `F.Cu`→top, `B.Cu`→bottom, `*.Cu`→ทั้งสอง
  - ไฟล์ที่ไม่ขึ้นต้นด้วย `(kicad_pcb` → `DesignReadError('ไฟล์นี้ไม่ใช่ .kicad_pcb')`

- [ ] **Step 1: test ที่ fail**

```python
def test_rotated_pad_position(tmp_path):
    f = tmp_path / 'a.kicad_pcb'
    f.write_text('(kicad_pcb (footprint "x" (at 10 20 90) (property "Reference" "U1") (property "Value" "LM7805")'
                 ' (pad "1" thru_hole rect (at 1 0) (layers "*.Cu") (net 1 "VIN") (pinfunction "VI"))))')
    d = read_kicad(f)
    assert d.anchors == [pytest.approx((10, -19))]
    assert d.pins == {'VIN': [Pin('U1', '1', 'LM7805', 'VI')]}

def test_matches_kicad_gerber_sample():
    board = read_board(KICAD_SAMPLE_ZIP)          # ตัวอย่าง KiCad ที่มีอยู่ใน samples/ คู่กับ .kicad_pcb
    apply_design(board, read_kicad(KICAD_SAMPLE_PCB))
    assert 'GND' in board.net_names
```
  ถ้าใน `samples/` ไม่มีคู่ Gerber + `.kicad_pcb` ให้ export จากบอร์ดเปิดที่สัญญาอนุญาตใน `data/SOURCES.md` 1 บอร์ด แล้วบันทึกที่มาใน `samples/README`

- [ ] **Step 2:** รัน → FAIL
- [ ] **Step 3:** ย้าย `parse`/`_get` มาไว้ `pcb_checker/kicad.py` แล้วเขียน `read_kicad`
- [ ] **Step 4:** `pytest -q` → ผ่าน (รวม `test_read_kicad_pcb` เดิม)
- [ ] **Step 5: Commit** `"Read .kicad_pcb design files"`

### Task 9: เว็บฝั่งเซิร์ฟเวอร์

**Files:**
- Modify: `web/jobs.py`, `web/app.py`
- Test: `tests/test_web.py`

**Interfaces:**
- Consumes: Task 1, 5, 6, 7, 8
- Produces (API):
  - `POST /api/boards` รับ `design` เป็น `.json` ของ EasyEDA หรือ `.kicad_pcb` (ดูจากเนื้อไฟล์) ผลเพิ่ม:
    - `guesses: {ชื่อเส้น: {amps, by, sure, source}}` สำหรับเส้น power และ ground (ground ใช้ `ground_guess`)
    - `capacity: {ชื่อเส้น: {width, amps}}` สำหรับเส้น power และ ground ที่ `capacity()` ไม่เป็น None
    - `advice: [{rule, refs, boxes, text}]` และ `advice_skipped: [str]` ไม่มีไฟล์ออกแบบ → `advice=[]` และ `advice_skipped=['การต่อวงจร: ไม่ได้แนบไฟล์โปรเจกต์']`
    - `has_design: bool`
  - `Rail` เพิ่ม `guessed: bool = False` (true เมื่อค่ามาจากการเดาและผู้ใช้ไม่ได้แก้)
  - `POST /api/boards/{key}/check` ผลเพิ่ม `capacity` ของ rails ทุกเส้น (รวมเส้นที่ผู้ใช้คลิกเพิ่ม)
    ปัญหา `power_width` ที่ `guessed` และ `narrow_spot` ต่อท้าย `issues` แบบข้อความสำเร็จรูปเหมือน `outline_open` ไม่ส่งเข้า `facts`/`summary_lines`

- [ ] **Step 1: test ที่ fail** (ใช้บอร์ด Power-Supply กับไฟล์ `.json` ใน `samples/` และ client แบบ test เดิม)

```python
def test_upload_returns_guess_capacity_and_advice(client, power_supply):
    r = client.post('/api/boards', files=power_supply).json()
    assert r['has_design'] and r['guesses']['VIN']['amps'] in LEVELS
    assert r['capacity']['VIN']['amps'] == pytest.approx(4.0, abs=.5)
    assert isinstance(r['advice'], list)

def test_gerber_only_has_capacity_but_no_guess(client, power_supply_gerber_only):
    r = client.post('/api/boards', files=power_supply_gerber_only).json()
    assert r['guesses'] == {} and r['advice_skipped'] == ['การต่อวงจร: ไม่ได้แนบไฟล์โปรเจกต์']

def test_guessed_issue_not_sent_to_summary(client, thin_board, monkeypatch):
    calls = []
    monkeypatch.setattr('web.app.summary_lines', lambda found: (calls.append(found), ([], False))[1])
    out = check(client, thin_board, amps=5, guessed=True)
    assert calls == [[]] and out['issues'][0]['text'].startswith('คาดว่า')

def test_user_amps_go_to_summary(client, thin_board, monkeypatch):
    calls = []
    monkeypatch.setattr('web.app.summary_lines', lambda found: (calls.append(found), (['x'] * len(found), False))[1])
    out = check(client, thin_board, amps=5, guessed=False)
    assert calls[0][0]['rule'] == 'power_width' and 'คาดว่า' not in out['issues'][0]['text']
```

- [ ] **Step 2:** รัน → FAIL
- [ ] **Step 3:** เขียนโค้ด งานหนัก (อ่านไฟล์, capacity, wiring) อยู่ใน `jobs.open_board`/`jobs.check` ใน process แยกเหมือนเดิม ส่วนถามโมเดลอยู่ใน `app.py` แบบ `net_roles`
- [ ] **Step 4:** `pytest -q` → ผ่าน
- [ ] **Step 5: Commit** `"Serve current guesses, capacity and wiring advice"`

### Task 10: เว็บฝั่งหน้าจอ

**Files:**
- Modify: `web/static/app.js`, `web/static/index.html`, `web/static/style.css`

**Interfaces:**
- Consumes: API จาก Task 9

- [ ] **Step 1:** แถวเส้นไฟตาม spec 4.5: ชื่อ | `กว้าง X mm → รับได้ ~Y A` | `คาดว่า ~Z A (จาก U2 LM7805)` หรือ `ไม่รู้กระแส ใส่เองได้` | ป้าย `⚠ ไม่แน่ใจ` เมื่อ `sure=false` | ช่องกระแส
  ช่องกระแสเติมค่าที่เดาไว้ล่วงหน้า แต่แสดงเป็นค่าเดา (สีจาง) ถ้าผู้ใช้พิมพ์ทับ `guessed=false` ปุ่มคืนค่าเดากลับมาได้
  เส้นกราวด์อยู่ในรายการด้วย เหตุผลเขียนว่า `ตามเส้นไฟที่มากที่สุด`
- [ ] **Step 2:** กล่อง "ข้อแนะนำการต่อวงจร" สีเหลือง แยกจากรายการปัญหา คลิกแล้วซูมไปที่กรอบ แสดง `advice_skipped` ในส่วน "ไม่ได้ตรวจ" เดิม
- [ ] **Step 3:** เมื่อ `has_design=false` แสดงข้อความ: "แนบไฟล์โปรเจกต์ (.json ของ EasyEDA หรือ .kicad_pcb) แล้วจะเดากระแสและตรวจการต่อวงจรให้ได้" พร้อมวิธี export สั้น ๆ ของทั้งสองโปรแกรม ช่องแนบไฟล์รับ `.json,.kicad_pcb`
- [ ] **Step 4: ตรวจด้วยเบราว์เซอร์** เปิดเว็บด้วย launch config `pcb-web` แล้วลอง 3 กรณี: Power-Supply + `.json`, Gerber อย่างเดียว, แก้ค่าที่เดาแล้วกดตรวจ ดูทั้งจอคอมและจอมือถือ (375 px) ไม่มี error ใน console
- [ ] **Step 5:** `pytest -q` → ผ่าน
- [ ] **Step 6: Commit** `"Show capacity, guessed currents and wiring advice on the page"`

### Task 11: เอกสาร

**Files:**
- Modify: `README.md`, `web/README.md`, `docs/2026-12-13-pcb-checker-design.md` (บรรทัดเดียวชี้ไปเอกสารใหม่ที่หัวข้อ 7)

- [ ] **Step 1:** README บอกงานที่ 3 ของโมเดล, ไฟล์ที่รับได้, และวิธีวัดผลงานใหม่
- [ ] **Step 2: Commit** `"Document current guessing and wiring checks"`

## หลังจบแผน

สร้างชุดข้อมูลใหม่แล้วจึงเทรนบน `ubuntu2` ด้วย `bash train/run_all.sh qwen` ตามเดิม
**ต้องแก้อาการเครื่องค้างก่อน** (BIOS Power Supply Idle Control + ทดสอบโหลดหนัก) ตามบันทึกเมื่อ 15 ธ.ค.
