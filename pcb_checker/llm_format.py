"""รูปแบบข้อความที่คุยกับโมเดล ใช้ไฟล์เดียวกันทั้งตอนสร้างชุดข้อมูล ตอนวัดผล และตอนใช้จริง"""
import json
import re

ROLES = ('power', 'ground', 'signal')
BATCH = 10      # เส้นต่อหนึ่งคำถาม
MAX_PINS = 8    # ขาต่อเส้นที่แสดง
PASSIVE = re.compile(r'^(R|C|L|D|FB|TP|H|J|P)\d')

NETS_SYSTEM = (
    'คุณจำแนกหน้าที่ของเส้นบน PCB จากชื่อเส้นและขาอุปกรณ์ที่ต่ออยู่\n'
    'power = ไฟเลี้ยงหรือเส้นที่กินกระแสมาก, ground = กราวด์, signal = สัญญาณ\n'
    'ตอบเป็น JSON บรรทัดเดียว เช่น {"1": "power", "2": "signal"} ห้ามมีข้อความอื่น')
SUMMARY_SYSTEM = (
    'คุณสรุปผลตรวจ PCB เป็นภาษาไทยสั้น ๆ ให้นักศึกษา ข้อละหนึ่งบรรทัด เรียงตามลำดับที่ให้มา\n'
    'ใช้เฉพาะตัวเลขที่ให้มา ห้ามคำนวณหรือเพิ่มตัวเลขเอง')

# เรียงจากเรื่องที่อันตรายที่สุด
RULES = {'power_width': 'เส้นไฟแคบ', 'copper_gap': 'ทองแดงชิดกัน', 'hole_gap': 'ทองแดงใกล้รู',
         'ring': 'วงทองแดงรอบรูบาง', 'edge_gap': 'ทองแดงใกล้ขอบบอร์ด'}
TEMPLATES = {
    'power_width': ['เส้นไฟ {net} {layer}กว้าง {m} mm ควรกว้างอย่างน้อย {r} mm{n}',
                    '{net} {layer}แคบไป ({m} mm) ขยายเส้นเป็น {r} mm ขึ้นไป{n}'],
    'copper_gap': ['{net} {layer}อยู่ชิดทองแดงเส้นอื่นแค่ {m} mm ควรห่างอย่างน้อย {r} mm{n}',
                   'เว้นระยะ {net} {layer}จากเส้นข้างเคียงเป็น {r} mm ขึ้นไป ตอนนี้ {m} mm{n}'],
    'hole_gap': ['{net} {layer}ใกล้รูเจาะเกินไป ห่าง {m} mm ควรห่างอย่างน้อย {r} mm{n}',
                 'ขยับ {net} {layer}ออกจากรูเจาะเป็น {r} mm ขึ้นไป ตอนนี้ {m} mm{n}'],
    'ring': ['วงทองแดงรอบรูของ {net} {layer}เหลือ {m} mm ควรมีอย่างน้อย {r} mm{n}',
             'ขยาย pad ของ {net} {layer}ให้วงรอบรูหนา {r} mm ขึ้นไป ตอนนี้ {m} mm{n}'],
    'edge_gap': ['{net} {layer}ใกล้ขอบบอร์ด {m} mm ควรห่างอย่างน้อย {r} mm{n}',
                 'ขยับ {net} {layer}ให้ห่างขอบบอร์ด {r} mm ขึ้นไป ตอนนี้ {m} mm{n}']}
LAYERS = {'top': 'ด้านบน', 'bottom': 'ด้านล่าง'}


def net_line(number, name, pins):
    """pins: [(ref, number, value)] เอา IC ขึ้นก่อนเพราะบอกหน้าที่ได้ชัดกว่า R/C"""
    pins = [(r, n, '' if v == '~' else v) for r, n, v in pins]
    order = sorted(pins, key=lambda p: bool(PASSIVE.match(p[0])))
    shown = ', '.join(f'{r}.{n}({v[:24]})' if v else f'{r}.{n}' for r, n, v in order[:MAX_PINS])
    more = f' และอีก {len(pins) - MAX_PINS} ขา' if len(pins) > MAX_PINS else ''
    return f'{number}. {name or "ไม่ทราบชื่อ"}: {shown}{more}'


def nets_messages(nets):
    """nets: [(ชื่อ, pins)] ไม่เกิน BATCH เส้น"""
    body = '\n'.join(net_line(i, name, pins) for i, (name, pins) in enumerate(nets, 1))
    return [{'role': 'system', 'content': NETS_SYSTEM}, {'role': 'user', 'content': body}]


def nets_answer(roles):
    return json.dumps({str(i): r for i, r in enumerate(roles, 1)})


def parse_roles(text, count, partial=False):
    """คืน [role] ครบ count ตัว หรือ None ถ้าตอบผิดรูปแบบ
    partial=True: ข้อที่ตอบไม่ได้เป็น None แทนการทิ้งทั้งชุด (ใช้ตอนใช้งานจริง ส่วนการวัดผลใช้แบบเข้ม)"""
    text = re.sub(r'<think>.*?</think>', '', text, flags=re.S)
    m = re.search(r'\{[^{}]*\}', text)
    try:
        got = json.loads(m[0]) if m else None
    except json.JSONDecodeError:
        return None
    roles = [got.get(str(i)) for i in range(1, count + 1)] if isinstance(got, dict) else []
    if partial:
        return [r if r in ROLES else None for r in roles] if roles else None
    return roles if len(roles) == count and len(got) == count and all(r in ROLES for r in roles) else None


def facts(issues):
    """รวมปัญหาชนิดเดียวกันบนเส้นเดียวกันเป็นข้อเดียว แล้วเรียงตามความสำคัญ"""
    found = {}
    for i in issues:
        found.setdefault((i.rule, i.net, i.layer), []).append(i)
    out = []
    for (rule, net, layer), same in found.items():
        worst = min(same, key=lambda i: i.measured / i.required)
        out.append({'rule': rule, 'net': net, 'layer': layer, 'measured': round(worst.measured, 2),
                    'required': round(worst.required, 2), 'count': sum(len(i.boxes) for i in same),
                    'boxes': [b for i in same for b in i.boxes]})
    rank = list(RULES)
    return sorted(out, key=lambda f: (rank.index(f['rule']), f['measured'] / f['required']))


def summary_messages(found):
    body = '\n'.join(
        f'{n}. {RULES[f["rule"]]} | {f["net"] or "ไม่ทราบชื่อ"} | {LAYERS[f["layer"]]} | '
        f'วัดได้ {f["measured"]:.2f} mm | ต้อง {f["required"]:.2f} mm | {f["count"]} จุด'
        for n, f in enumerate(found, 1)) or 'ไม่พบปัญหา'
    return [{'role': 'system', 'content': SUMMARY_SYSTEM}, {'role': 'user', 'content': body}]


def write_summary(found, style=0):
    """ข้อความสำเร็จรูป ใช้สร้างชุดข้อมูล และใช้แทนเมื่อโมเดลตอบไม่ผ่านการตรวจ"""
    return '\n'.join(f'{n}. ' + TEMPLATES[f['rule']][style].format(
        net=f['net'] or 'เส้นไม่ทราบชื่อ', layer=LAYERS[f['layer']], m=f'{f["measured"]:.2f}', r=f'{f["required"]:.2f}',
        n=f' ({f["count"]} จุด)' if f['count'] > 1 else '') for n, f in enumerate(found, 1)) or 'ไม่พบปัญหาในข้อที่ตรวจ'


def summary_is_safe(text, found):
    """ทุกบรรทัดต้องพูดถึงข้อของตัวเอง ใช้ตัวเลขถูกตัว และไม่มีตัวเลขแปลกปลอม"""
    lines = [s for s in text.strip().splitlines() if s.strip()]
    if not found:
        return len(lines) == 1 and 'ไม่พบ' in text and not re.search(r'\d', text)
    if len(lines) != len(found):
        return False
    for n, (line, f) in enumerate(zip(lines, found), 1):
        name = f['net'] or 'ไม่ทราบชื่อ'
        if not line.startswith(f'{n}. ') or name not in line:
            return False
        numbers = re.findall(r'\d+(?:\.\d+)?', line[len(f'{n}. '):].replace(name, ' ', 1))
        need = [f'{f["measured"]:.2f}', f'{f["required"]:.2f}']
        if not all(x in numbers for x in need) or set(numbers) - {*need, str(f['count'])}:
            return False
    return True


# ---- งานที่ 3: เดากระแสของเส้นไฟ ----
CURRENT_SYSTEM = (
    'คุณประเมินกระแสสูงสุดของเส้นไฟบน PCB จากอุปกรณ์ที่ต่ออยู่\n'
    'ตอบเป็นขั้นใดขั้นหนึ่ง: 0.1, 0.3, 0.5, 1, 2, 3, 5, 10 (แอมป์) ไม่แน่ใจให้เลือกขั้นที่สูงกว่า\n'
    'ถ้ามีแหล่งจ่ายและรู้จักอุปกรณ์ปลายทางครบทุกตัว ใช้ผลรวมของปลายทาง แต่ไม่เกินที่แหล่งจ่ายทนได้\n'
    'ถ้ามีชิปหรือขั้วต่อที่ไม่รู้จัก ใช้ค่าที่แหล่งจ่ายทนได้\n'
    'by คือ ref ของอุปกรณ์ที่ใช้ตัดสิน ต้องเป็นอุปกรณ์ที่อยู่ในบรรทัดของเส้นนั้น\n'
    'ถ้าดูไม่ออกให้ตอบ {"amps": null}\n'
    'ตอบเป็น JSON บรรทัดเดียว เช่น {"1": {"amps": 2, "by": ["U2"]}, "2": {"amps": null}} ห้ามมีข้อความอื่น')


def _pin(p):
    from .easyeda import Pin
    return p if isinstance(p, Pin) else Pin(*p)


def visible_pins(pins, table):
    """ขาที่แสดงให้โมเดลเห็น: ต้นทางไฟก่อน ตามด้วยอุปกรณ์ในตาราง อุปกรณ์อื่น (รวมขั้วต่อ) แล้วจึง R/C"""
    from .parts import PASS_THROUGH

    def rank(p):
        part = table.match(p.value)
        if part and part.kind in ('source', 'regulator'):
            return 0
        if part:
            return 1
        return 3 if PASS_THROUGH.match(p.ref) else 2
    return sorted((_pin(p) for p in pins), key=rank)[:MAX_PINS]


def current_line(number, name, pins, table):
    shown = visible_pins(pins, table)
    text = ', '.join(f'{p.ref}.{p.number}{" " + p.func if p.func else ""}' + (f'({p.value[:24]})' if p.value and p.value != '~' else '')
                     for p in shown)
    more = f' และอีก {len(pins) - len(shown)} ขา' if len(pins) > len(shown) else ''
    return f'{number}. {name or "ไม่ทราบชื่อ"}: {text}{more}'


def current_messages(nets, table):
    """nets: [(ชื่อ, pins)] ไม่เกิน BATCH เส้น"""
    body = '\n'.join(current_line(i, name, pins, table) for i, (name, pins) in enumerate(nets, 1))
    return [{'role': 'system', 'content': CURRENT_SYSTEM}, {'role': 'user', 'content': body}]


def current_answer(guesses):
    return json.dumps({str(i): {'amps': g.amps, 'by': list(g.by)} if g else {'amps': None}
                       for i, g in enumerate(guesses, 1)}, ensure_ascii=False)


def parse_currents(text, count):
    """คืน [{'amps', 'by'} หรือ None] ครบ count ข้อ หรือ None ถ้าตอบผิดรูปแบบ"""
    from .parts import LEVELS
    text = re.sub(r'<think>.*?</think>', '', text or '', flags=re.S)
    start = text.find('{')
    try:
        got = json.JSONDecoder().raw_decode(text[start:])[0] if start >= 0 else None
    except json.JSONDecodeError:
        return None
    if not isinstance(got, dict) or set(got) != {str(i) for i in range(1, count + 1)}:
        return None
    out = []
    for i in range(1, count + 1):
        item = got[str(i)]
        if item is None or (isinstance(item, dict) and item.get('amps', 0) is None):
            out.append(None)
            continue
        if not isinstance(item, dict) or item.get('amps') not in LEVELS or isinstance(item.get('amps'), bool):
            return None
        by = item.get('by')
        if not isinstance(by, list) or not by or not all(isinstance(b, str) and b for b in by):
            return None
        out.append({'amps': item['amps'], 'by': tuple(by)})
    return out


# ---- งานที่ 4: บอกหมวดวงจรของ IC ----
KINDS = ('power_linear', 'power_buck', 'power_boost', 'rectifier', 'charger', 'timer', 'motor', 'mcu', 'opamp',
         'sensor', 'comm', 'led', 'other')
CIRCUIT_SYSTEM = (
    'คุณบอกว่า IC แต่ละตัวบน PCB ทำหน้าที่เป็นวงจรอะไร จากชื่อรุ่นและสิ่งที่ต่อกับแต่ละขา\n'
    'หมวด: power_linear (regulator แบบเชิงเส้น), power_buck (step-down), power_boost (step-up), rectifier (เรียงกระแส), '
    'charger (ชาร์จแบต), timer (555 และวงจรตั้งเวลา/กำเนิดความถี่), motor (ขับมอเตอร์), mcu (ไมโครคอนโทรลเลอร์), '
    'opamp (ออปแอมป์/คอมพาเรเตอร์), sensor (เซนเซอร์), comm (สื่อสาร เช่น USB-UART, RS485, CAN), led (ขับ LED), other (อื่น ๆ)\n'
    'name คือชื่อวงจรภาษาไทยสั้น ๆ ถ้าไม่แน่ใจให้ตอบ {"kind": null}\n'
    'ตอบเป็น JSON บรรทัดเดียว เช่น {"1": {"kind": "timer", "name": "วงจรกำเนิดความถี่ 555"}, "2": {"kind": null}} ห้ามมีข้อความอื่น')
CIRCUIT_BATCH = 5     # IC ต่อหนึ่งคำถาม (10 ตัวยาวเกิน 2048 token ในบอร์ดจริงบางบอร์ด)
CIRCUIT_PINS = 8      # ขาต่อ IC ที่แสดง
CIRCUIT_NEAR = 3      # อุปกรณ์ต่อขาที่แสดง
IC_REF = re.compile(r'^(U|IC)\d', re.I)
GROUND_NAME = re.compile(r'^(GND|AGND|DGND|PGND|SGND|VSS|0V|GNDA|GNDD)\b', re.I)


def _natural(text):
    return [int(t) if t.isdigit() else t for t in re.split(r'(\d+)', text)]


def ic_items(net_pins, roles):
    """[(ref, value, [(Pin, ชื่อเส้น หรือ 'GND', [Pin อื่นบนเส้น])])] ของ IC ทุกตัว เรียงตาม ref"""
    by_ref = {}
    for net, pins in net_pins.items():
        ground = roles.get(net) == 'ground' or bool(GROUND_NAME.match(net or ''))
        for p in pins:
            if IC_REF.match(p.ref):
                others = [q for q in pins if q.ref != p.ref]
                by_ref.setdefault(p.ref, []).append((p, 'GND' if ground else net, [] if ground else others))
    return [(ref, pins[0][0].value, sorted(pins, key=lambda x: _natural(x[0].number)))
            for ref, pins in sorted(by_ref.items(), key=lambda x: _natural(x[0]))]


def circuit_line(number, ref, value, pins):
    parts = []
    for p, net, others in pins[:CIRCUIT_PINS]:
        near = ', '.join(f'{q.ref} {q.value[:12]}'.strip() for q in others[:CIRCUIT_NEAR])
        more = ' …' if len(others) > CIRCUIT_NEAR else ''
        label = f'{p.number} {p.func[:10]}' if p.func else p.number
        parts.append(f'{label}→{net[:16] or "?"}' + (f' [{near}{more}]' if near else ''))
    rest = f'; และอีก {len(pins) - CIRCUIT_PINS} ขา' if len(pins) > CIRCUIT_PINS else ''
    return f'{number}. {ref} ({value[:24] or "?"}): ' + '; '.join(parts) + rest


def circuit_messages(items):
    """items: จาก ic_items ไม่เกิน CIRCUIT_BATCH ตัว"""
    body = '\n'.join(circuit_line(i, *item) for i, item in enumerate(items, 1))
    return [{'role': 'system', 'content': CIRCUIT_SYSTEM}, {'role': 'user', 'content': body}]


def circuit_answer(labels):
    return json.dumps({str(i): {'kind': x[0], 'name': x[1]} if x else {'kind': None}
                       for i, x in enumerate(labels, 1)}, ensure_ascii=False)


def parse_circuits(text, count):
    """คืน [(kind, name) หรือ None] ครบ count ข้อ หรือ None ถ้าตอบผิดรูปแบบ"""
    text = re.sub(r'<think>.*?</think>', '', text or '', flags=re.S)
    start = text.find('{')
    try:
        got = json.JSONDecoder().raw_decode(text[start:])[0] if start >= 0 else None
    except json.JSONDecodeError:
        return None
    if not isinstance(got, dict) or set(got) != {str(i) for i in range(1, count + 1)}:
        return None
    out = []
    for i in range(1, count + 1):
        item = got[str(i)]
        if not isinstance(item, dict) or 'kind' not in item:
            return None
        kind, name = item['kind'], item.get('name')
        if kind is None:
            out.append(None)
        elif kind in KINDS and isinstance(name, str) and name.strip():
            out.append((kind, name.strip()))
        else:
            return None
    return out


# ---------- งานออกแบบ: ประโยค → สเปกวงจร ----------

DESIGN_FIELDS = {
    '555_astable': ('freq_hz', 'duty', 'supply_v'),
    '555_monostable': ('time_s', 'supply_v'),
    '555_pwm': ('freq_hz', 'supply_v', 'load_a'),
    'lm317': ('vout_v', 'vout_min_v', 'vout_max_v', 'vin_v', 'load_a'),
    'opamp_noninv': ('gain', 'gain_min', 'gain_max', 'supply_v'),
    'led': ('supply_v', 'led_a', 'color'),
}
DESIGN_SYSTEM = (
    'แปลงประโยคที่คนพิมพ์ขอวงจร เป็นสเปก JSON บรรทัดเดียว เลือก circuit จาก 6 แบบ:\n'
    '555_astable (กำเนิดความถี่ ไฟกะพริบ): freq_hz, duty (0–1), supply_v\n'
    '555_monostable (ตั้งเวลา หน่วงเวลา): time_s, supply_v\n'
    '555_pwm (ปรับความเร็วมอเตอร์ หรี่ไฟ PWM): freq_hz, supply_v, load_a\n'
    'lm317 (ภาคจ่ายไฟ แรงดันคงที่หรือปรับได้): vout_v หรือ vout_min_v กับ vout_max_v, vin_v, load_a\n'
    'opamp_noninv (ขยายสัญญาณ): gain หรือ gain_min กับ gain_max, supply_v\n'
    'led (ไฟ LED กับตัวต้านทาน): supply_v, led_a, color (red/yellow/green/blue/white)\n'
    'ถ้าไม่ใช่ 6 แบบนี้ ตอบ {"circuit": "unknown"}\n'
    'ใส่ทุกช่องของวงจรนั้นตามลำดับ ช่องที่ประโยคไม่ได้บอกให้เป็น null '
    'ตัวเลขเป็นหน่วยฐาน (Hz, s, V, A, เท่า) เช่น 2 kHz → 2000, 500 มิลลิวินาที → 0.5, 20 mA → 0.02')


def design_messages(text):
    return [{'role': 'system', 'content': DESIGN_SYSTEM}, {'role': 'user', 'content': text}]


def design_answer(spec):
    """คำตอบที่ต้องการ: ช่องตามลำดับของวงจร (unknown มีแค่ circuit)"""
    c = spec['circuit']
    out = {'circuit': c, **{k: spec.get(k) for k in DESIGN_FIELDS.get(c, ())}}
    return json.dumps(out, ensure_ascii=False)


def parse_design(text):
    """อ่านสเปกจากคำตอบโมเดล คืน dict หรือ None ถ้าไม่ใช่ JSON object ที่มี circuit"""
    text = re.sub(r'<think>.*?</think>', '', text or '', flags=re.S)
    start = text.find('{')
    try:
        got = json.JSONDecoder().raw_decode(text[start:])[0] if start >= 0 else None
    except json.JSONDecodeError:
        return None
    return got if isinstance(got, dict) and 'circuit' in got else None
