"""สเปกของวงจรที่ออกแบบได้ ค่าที่เดาให้ และช่วงที่รับ (เอกสารออกแบบ 2026-12-17 ข้อ 4)"""
from dataclasses import dataclass, field

CIRCUITS = {
    '555_astable': {'name': 'วงจรกำเนิดความถี่ / ไฟกะพริบ 555', 'fields': ('freq_hz', 'duty', 'supply_v'),
                    'defaults': {'duty': 0.5, 'supply_v': 9}},
    '555_monostable': {'name': 'วงจรตั้งเวลา 555', 'fields': ('time_s', 'supply_v'), 'defaults': {'supply_v': 9}},
    '555_pwm': {'name': 'วงจรปรับความเร็วมอเตอร์ PWM 555', 'fields': ('freq_hz', 'supply_v', 'load_a'),
                'defaults': {'freq_hz': 25000, 'supply_v': 12, 'load_a': 1}},
    'lm317': {'name': 'ภาคจ่ายไฟปรับได้ LM317', 'fields': ('vout_v', 'vout_min_v', 'vout_max_v', 'vin_v', 'load_a'),
              'defaults': {'load_a': 0.5}},
    'opamp_noninv': {'name': 'วงจรขยายสัญญาณออปแอมป์ (ไม่กลับเฟส)', 'fields': ('gain', 'gain_min', 'gain_max', 'supply_v'),
                     'defaults': {'supply_v': 12}},
    # ไฟเลี้ยง LED เอกสารไม่ได้กำหนดค่าเดา: เลือก 5 V (ไฟ USB) ให้ตรงกับที่นักศึกษาใช้บ่อย
    'led': {'name': 'ไฟ LED กับตัวต้านทาน', 'fields': ('supply_v', 'led_a', 'color'),
            'defaults': {'supply_v': 5, 'led_a': 0.01, 'color': 'red'}},
}
COLORS = {'red': 2.0, 'yellow': 2.1, 'green': 2.2, 'blue': 3.0, 'white': 3.0}  # Vf
COLOR_TH = {'red': 'แดง', 'yellow': 'เหลือง', 'green': 'เขียว', 'blue': 'น้ำเงิน', 'white': 'ขาว'}
LABELS = {'freq_hz': ('ความถี่', 'Hz'), 'duty': ('duty', ''), 'supply_v': ('ไฟเลี้ยง', 'V'), 'time_s': ('เวลา', 's'),
          'load_a': ('กระแสโหลด', 'A'), 'vout_v': ('แรงดันออก', 'V'), 'vout_min_v': ('แรงดันออกต่ำสุด', 'V'),
          'vout_max_v': ('แรงดันออกสูงสุด', 'V'), 'vin_v': ('แรงดันเข้า', 'V'), 'gain': ('อัตราขยาย', 'เท่า'),
          'gain_min': ('อัตราขยายต่ำสุด', 'เท่า'), 'gain_max': ('อัตราขยายสูงสุด', 'เท่า'), 'led_a': ('กระแส LED', 'A'),
          'color': ('สี', '')}


@dataclass
class Checked:
    spec: dict
    guessed: list = field(default_factory=list)
    problem: str | None = None


def unknown_text():
    return 'ทำได้เฉพาะ 6 วงจร: ' + ', '.join(c['name'] for c in CIRCUITS.values())


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v


def check_spec(spec):
    """เติมค่าที่เดาให้ แล้วตรวจว่าทำได้จริง คืน Checked (problem เป็นข้อความไทยเมื่อใช้ไม่ได้)"""
    if not isinstance(spec, dict):
        return Checked({}, problem='สเปกต้องเป็นชุดข้อมูล (JSON object)')
    circuit = spec.get('circuit')
    if not isinstance(circuit, str):  # list/dict ใช้กับ `in` ไม่ได้ (รีวิว 18 ธ.ค.)
        return Checked(spec, problem='ชื่อวงจรต้องเป็นข้อความ ' + unknown_text())
    if circuit == 'unknown':
        return Checked(spec, problem=unknown_text())
    if circuit not in CIRCUITS:
        return Checked(spec, problem=f'ไม่รู้จักวงจร "{circuit}" ' + unknown_text())
    info = CIRCUITS[circuit]
    extra = set(spec) - {'circuit', *info['fields']}
    if extra:
        return Checked(spec, problem='มีช่องที่วงจรนี้ไม่ใช้: ' + ', '.join(sorted(extra)))
    out = {'circuit': circuit, **{k: spec.get(k) for k in info['fields']}}
    for k in info['fields']:
        v = out[k]
        if v is None:
            continue
        if k == 'color':
            if not isinstance(v, str) or v not in COLORS:
                return Checked(out, problem=f'สี LED ต้องเป็น {", ".join(COLOR_TH.values())}')
        elif not _num(v) or v <= 0:
            return Checked(out, problem=f'{LABELS[k][0]} ต้องเป็นตัวเลขมากกว่า 0')
    guessed = []

    def guess(k, v):
        if out[k] is None:
            out[k] = v
            guessed.append(k)

    if circuit == 'lm317':
        top = out['vout_v'] if out['vout_v'] is not None else out['vout_max_v']
        if top is not None:
            guess('vin_v', top + 3)
    for k, v in info['defaults'].items():
        guess(k, v)
    problem = _limits(out)
    return Checked(out, guessed, problem)


def _range(out, one, lo, hi, what):
    """ค่าเดียวหรือช่วง: คืน (ต่ำ, สูง) หรือข้อความปัญหา"""
    if out[one] is not None:
        if out[lo] is not None or out[hi] is not None:
            return f'บอก{what}ได้แบบค่าเดียวหรือแบบช่วงอย่างใดอย่างหนึ่ง'
        return out[one], out[one]
    if out[lo] is None or out[hi] is None:
        return f'ยังไม่รู้{what}ที่ต้องการ'
    if out[lo] >= out[hi]:
        return f'{what}ต่ำสุดต้องน้อยกว่าสูงสุด'
    return out[lo], out[hi]


def _limits(out):
    c = out['circuit']
    if c in ('555_astable', '555_monostable', '555_pwm'):
        if not 4.5 <= out['supply_v'] <= 16:
            return 'NE555 ใช้ไฟเลี้ยง 4.5–16 V'
    if c in ('555_astable', '555_pwm'):
        if out['freq_hz'] is None:
            return 'ยังไม่รู้ความถี่ที่ต้องการ'
        if not 0.1 <= out['freq_hz'] <= 100e3:
            return 'วงจร 555 ทำความถี่ได้ 0.1 Hz – 100 kHz'
    if c == '555_astable' and not 0.01 <= out['duty'] <= 0.99:
        return 'duty ต้องอยู่ระหว่าง 1% ถึง 99%'
    if c == '555_monostable':
        if out['time_s'] is None:
            return 'ยังไม่รู้เวลาที่ต้องการ'
        if not 1e-3 <= out['time_s'] <= 1000:
            return 'วงจรตั้งเวลา 555 ทำเวลาได้ 1 ms – 1000 วินาที'
    if c == '555_pwm' and out['load_a'] > 5:
        return 'แม่แบบนี้ใช้ MOSFET IRF740 รองรับมอเตอร์ไม่เกิน 5 A'
    if c == 'lm317':
        got = _range(out, 'vout_v', 'vout_min_v', 'vout_max_v', 'แรงดันออก')
        if isinstance(got, str):
            return got
        lo, hi = got
        if lo < 1.25:
            return 'LM317 จ่ายได้ต่ำสุด 1.25 V'
        if out['vout_v'] is not None and out['vout_v'] <= 1.25:
            return 'LM317 แบบค่าเดียวต้องมากกว่า 1.25 V (1.25 V พอดีคือต่อขา ADJ ลงกราวด์ แม่แบบนี้ยังไม่มี)'
        if hi > 37:
            return 'LM317 จ่ายได้สูงสุด 37 V'
        if out['vin_v'] > 40:
            return 'LM317 รับแรงดันเข้าได้ไม่เกิน 40 V'
        if hi > out["vin_v"] - 3 + 1e-9:   # กันทศนิยม: 4.8 − 3 = 1.7999…
            return f'แรงดันออกต้องต่ำกว่า Vin อย่างน้อย 3 V (Vin {out["vin_v"]:g} V จ่ายได้ไม่เกิน {out["vin_v"] - 3:g} V)'
        if out['load_a'] > 1.5:
            return 'LM317 จ่ายกระแสได้ไม่เกิน 1.5 A'
    if c == 'opamp_noninv':
        got = _range(out, 'gain', 'gain_min', 'gain_max', 'อัตราขยาย')
        if isinstance(got, str):
            return got
        if got[0] < 1 or got[1] > 100:
            return 'วงจรขยายแบบไม่กลับเฟสทำอัตราขยายได้ 1–100 เท่า'
        if not 3 <= out['supply_v'] <= 32:
            return 'LM358 ใช้ไฟเลี้ยง 3–32 V'
    if c == 'led':
        vf = COLORS[out['color']]
        if out['supply_v'] < vf + 0.5:
            return f'ไฟเลี้ยงต้องสูงกว่าแรงดันตกของ LED สี{COLOR_TH[out["color"]]} ({vf:g} V) อย่างน้อย 0.5 V'
        if out['supply_v'] > 30:
            return 'แม่แบบนี้รองรับไฟเลี้ยง LED ไม่เกิน 30 V'
        if not 0.001 <= out['led_a'] <= 0.03:
            return 'กระแส LED ทั่วไปควรอยู่ระหว่าง 1–30 mA'
    return None
