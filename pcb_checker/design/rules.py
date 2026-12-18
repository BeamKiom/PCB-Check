"""กฎจับคำ: ประโยคไทย/อังกฤษ → สเปกวงจร ใช้แทนโมเดลเมื่อโมเดลไม่พร้อม และเป็นคู่เทียบตอนวัดผล"""
import re

from .spec import CIRCUITS

KINDS = (  # ลำดับสำคัญ: คำที่เจาะจงกว่ามาก่อน
    ('555_pwm', r'มอเตอร์|motor|pwm|ความเร็วรอบ|ปรับความเร็ว'),
    ('lm317', r'lm317|แหล่งจ่าย|ภาคจ่ายไฟ|จ่ายไฟ|regulator|เร[กค]ูเลเตอร์|power\s*supply|พาวเวอร์ซัพพลาย'),
    ('opamp_noninv', r'ขยาย|ออปแอมป์|ออปแอมป์|op-?amp|lm358|gain|แอมป์ขยาย'),
    ('555_monostable', r'ตั้งเวลา|หน่วง|ดีเลย์|delay|monostable|one.?shot|timer'),
    ('555_astable', r'กะพริบ|กระพริบ|ความถี่|เฮิ[รร]์?ตซ์|\bhz\b|\d\s*hz|astable|oscillat|ออสซิลเลเตอร์|blink|สัญญาณนาฬิกา'),
    ('led', r'led|แอลอีดี|หลอดไฟ|ไดโอดเปล่งแสง'),
)
PREFIX = {'k': 1e3, 'K': 1e3, 'กิโล': 1e3, 'M': 1e6, 'เมกะ': 1e6, 'm': 1e-3, 'มิลลิ': 1e-3, 'µ': 1e-6, 'u': 1e-6, 'ไมโคร': 1e-6}
UNITS = {'V': r'v|โวลต์|โวลท์|volt', 'Hz': r'hz|เฮิ[รร]์?ตซ์|ครั้งต่อวินาที|ครั้ง/วินาที|ครั้ง\s*ต่อ\s*วิ(?:นาที)?',
         'A': r'a|แอมป์|แอมแปร์|amp', 's': r'วินาที|วิ\b|sec|s\b', 'x': r'เท่า|x\b|times'}
NUM = r'(\d+(?:\.\d+)?)'
PFX = r'(k|K|M|m|µ|u|กิโล|เมกะ|มิลลิ|ไมโคร)?'
COLORS = (('red', r'แดง|red'), ('yellow', r'เหลือง|yellow'), ('green', r'เขียว|green'),
          ('blue', r'น้ำเงิน|ฟ้า|blue'), ('white', r'ขาว|white'))
VIN = re.compile(r'(จาก|อะแดปเตอร์|adapter|ไฟเข้า|ขาเข้า|input|vin)[^\d]{0,12}$', re.I)

IS_VIN = re.compile(r'(จาก|อะแดปเตอร์|adapter|หม้อแปลง|แบต|ถ่าน|ไฟเข้า|ขาเข้า|input|vin|from)[^\d]{0,15}$', re.I)
IS_VOUT = re.compile(r'(เป็น|เหลือ|ไฟออก|ขาออก|output|vout)[^\d]{0,5}$', re.I)


def _quantities(text):
    """[(หน่วย, ค่า, ค่าปลายช่วงหรือ None, ตำแหน่ง)] เรียงตามตำแหน่ง"""
    out, taken = [], []
    for unit, words in UNITS.items():
        for rng in (True, False):
            pattern = (NUM + r'\s*' + PFX + r'\s*(?:' + words + r')?\s*(?:ถึง|-|–|~|to)\s*' if rng else '') + \
                NUM + r'\s*' + PFX + r'\s*(?:' + words + r')'
            for m in re.finditer(pattern, text, re.I):
                if any(a <= m.start() < b or m.start() <= a < m.end() for a, b in taken):
                    continue
                g = m.groups()
                if rng:
                    lo, hi = float(g[0]) * PREFIX.get(g[1] or '', 1), float(g[2]) * PREFIX.get(g[3] or '', 1)
                    if not g[1] and g[3]:  # "1-2kHz" คำนำหน้าใช้ร่วมกัน
                        lo *= PREFIX[g[3]]
                else:
                    lo, hi = float(g[0]) * PREFIX.get(g[1] or '', 1), None
                if unit in ('V', 'x') and g[-1] in ('m', 'มิลลิ', 'M'):  # mV/Mx ไม่ใช้ ถือว่าพิมพ์ติดกัน
                    continue
                out.append((unit, lo, hi, m.start()))
                taken.append((m.start(), m.end()))
    return sorted(out, key=lambda q: q[3])


def lm317_volts(text):
    """แรงดันเข้า/ออกที่ประโยคบอกชัด ("5V จากอะแดปเตอร์ 12V") หรือ None ถ้าไม่ชัด ใช้ตรวจคำตอบของโมเดล"""
    text = text or ''
    volts = [q for q in _quantities(text) if q[0] == 'V']
    if len(volts) != 2:
        return None
    into = [q for q in volts if IS_VIN.search(text[:q[3]])]
    out = [q for q in volts if q not in into]
    if not into and IS_VOUT.search(text[:volts[1][3]]):   # "แปลงไฟ 12V เป็น 5V"
        into, out = volts[:1], volts[1:]
    if len(into) != 1 or into[0][2] is not None:
        return None
    one = out[0][2] is None
    return {'vout_v': out[0][1] if one else None, 'vout_min_v': None if one else out[0][1],
            'vout_max_v': out[0][2], 'vin_v': into[0][1]}


def _kind(text):
    for kind, words in KINDS:
        if re.search(words, text, re.I):
            return kind
    if re.search(r'\d\s*(v|โวลต์).*(จาก|from)\D{0,15}\d+(\.\d+)?\s*(v|โวลต์)', text, re.I):  # "ไฟ 3.3V จาก 5V"
        return 'lm317'
    return 'unknown'


def parse_rules(text):
    text = text or ''
    kind = _kind(text)
    if kind == 'unknown':
        return {'circuit': 'unknown'}
    spec = {'circuit': kind, **{k: None for k in CIRCUITS[kind]['fields']}}
    qs = _quantities(text)
    first = lambda unit: next((q for q in qs if q[0] == unit), None)
    volts = [q for q in qs if q[0] == 'V']
    supply = next((q for q in volts if q[2] is None), None)
    if 'supply_v' in spec and supply:
        spec['supply_v'] = supply[1]
    hz, sec, amp, times = first('Hz'), first('s'), first('A'), first('x')
    if kind in ('555_astable', '555_pwm'):
        if hz:
            spec['freq_hz'] = hz[1]
        elif sec and kind == '555_astable' and sec[1] > 0:  # "กะพริบทุก 0.5 วินาที"
            spec['freq_hz'] = 1 / sec[1]
    if kind == '555_monostable' and sec:
        spec['time_s'] = sec[1]
    if kind == '555_pwm' and amp:
        spec['load_a'] = amp[1]
    if kind == '555_astable':
        duty = re.search(r'duty\D{0,10}(\d+(?:\.\d+)?)\s*%|(\d+(?:\.\d+)?)\s*%', text, re.I)
        if duty:
            spec['duty'] = float(duty[1] or duty[2]) / 100
    if kind == 'lm317':
        outs = []
        for q in volts:
            if VIN.search(text[:q[3]]) and spec['vin_v'] is None and q[2] is None:
                spec['vin_v'] = q[1]
            else:
                outs.append(q)
        if outs:
            q = outs[0]
            if q[2] is not None:
                spec['vout_min_v'], spec['vout_max_v'] = q[1], q[2]
            else:
                spec['vout_v'] = q[1]
        if amp:
            spec['load_a'] = amp[1]
    if kind == 'opamp_noninv' and times:
        if times[2] is not None:
            spec['gain_min'], spec['gain_max'] = times[1], times[2]
        else:
            spec['gain'] = times[1]
    if kind == 'led':
        if amp:
            spec['led_a'] = amp[1]
        spec['color'] = next((c for c, w in COLORS if re.search(w, text, re.I)), None)
    return spec
