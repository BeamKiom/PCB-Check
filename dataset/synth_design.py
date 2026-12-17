"""ข้อมูลงานออกแบบ: ประโยคขอวงจร → สเปก JSON

แม่แบบประโยคลำดับที่หาร 5 ลงตัว (0, 5, 10, …) ใช้เฉพาะชุดทดสอบ วัดว่าโมเดลเข้าใจรูปประโยคใหม่ ไม่ใช่จำแม่แบบ
ช่องในแม่แบบ: {ชื่อช่อง} เขียนพร้อมหน่วยแบบสุ่ม, {ชื่อช่อง!n} เขียนแค่ตัวเลข (เช่นช่วง "1.25 ถึง 12V")
"""
import random
import re

from pcb_checker.design.spec import CIRCUITS
from pcb_checker.llm_format import design_answer, design_messages

UNKNOWN_SHARE = .15

SENTENCES = {
    '555_astable': [
        'ไฟกะพริบ {freq_hz} ใช้ถ่าน {supply_v}',
        'อยากได้วงจรไฟกะพริบ {freq_hz}',
        'ทำวงจรกำเนิดความถี่ {freq_hz} ไฟเลี้ยง {supply_v}',
        'วงจร 555 astable ความถี่ {freq_hz} duty {duty}',
        'ขอวงจรสร้างสัญญาณสี่เหลี่ยม {freq_hz} จากไฟ {supply_v}',
        'ช่วยออกแบบออสซิลเลเตอร์ 555 ที่ {freq_hz} หน่อย',
        'LED กะพริบเร็ว {freq_hz} ไฟ {supply_v} duty cycle {duty}',
        'เครื่องกำเนิดสัญญาณนาฬิกา {freq_hz} ใช้ NE555',
        'อยากได้ clock {freq_hz} สำหรับต่อเข้าไมโคร ไฟ {supply_v}',
        'วงจร 555 แบบ astable {freq_hz}',
        'ไฟกระพริบเตือน {freq_hz} duty {duty} แบต {supply_v}',
        'ทำ square wave {freq_hz} ด้วย 555 ไฟเลี้ยง {supply_v}',
    ],
    '555_monostable': [
        'ตั้งเวลา {time_s} ไฟ {supply_v}',
        'วงจรหน่วงเวลา {time_s} ด้วย 555',
        'กดปุ่มแล้วไฟติด {time_s} แล้วดับเอง',
        'ทำ timer {time_s} ใช้ไฟ {supply_v}',
        'วงจร 555 monostable เวลา {time_s}',
        'อยากได้วงจรจับเวลา {time_s} หลังกดสวิตช์',
        'one shot pulse ยาว {time_s} ไฟเลี้ยง {supply_v}',
        'หน่วงเวลาปิดไฟ {time_s} แบต {supply_v}',
        'ไฟติดค้าง {time_s} หลังจากกด',
        'วงจรตั้งเวลา {time_s}',
        'ออกแบบ monostable ให้ได้พัลส์กว้าง {time_s} ไฟ {supply_v}',
        'ทริกแล้วให้ output high นาน {time_s}',
    ],
    '555_pwm': [
        'ปรับความเร็วมอเตอร์ {supply_v} {load_a}',
        'วงจร PWM คุมมอเตอร์ DC ไฟ {supply_v} กระแส {load_a}',
        'หรี่ความเร็วพัดลม {supply_v}',
        'ทำ PWM ความถี่ {freq_hz} ขับมอเตอร์ {load_a}',
        'ควบคุมความเร็วมอเตอร์ด้วย 555 ไฟ {supply_v}',
        'motor speed control {supply_v} {load_a} ความถี่ {freq_hz}',
        'อยากได้วงจรปรับรอบมอเตอร์ กินกระแส {load_a}',
        'วงจร PWM 555 ขับ MOSFET มอเตอร์ {supply_v}',
        'ปรับความเร็วปั๊มน้ำ DC {supply_v} {load_a}',
        'PWM {freq_hz} ปรับ duty ได้ สำหรับมอเตอร์ {supply_v}',
        'ทำตัวปรับรอบมอเตอร์ {load_a} ใช้แบต {supply_v}',
        'คุมมอเตอร์ด้วย pwm ที่ {freq_hz}',
    ],
    'lm317': [
        'แหล่งจ่าย {vout_v} จากอะแดปเตอร์ {vin_v}',
        'ภาคจ่ายไฟปรับได้ {vout_min_v!n} ถึง {vout_max_v} จาก {vin_v}',
        'อยากได้ไฟ {vout_v} ใช้ LM317 ไฟเข้า {vin_v}',
        'วงจรลดแรงดันจาก {vin_v} เหลือ {vout_v} กระแส {load_a}',
        'power supply ปรับได้ {vout_min_v!n}-{vout_max_v}',
        'ทำ regulator {vout_v} {load_a} ไฟเข้า {vin_v}',
        'แปลงไฟ {vin_v} เป็น {vout_v}',
        'แหล่งจ่ายปรับแรงดันได้ตั้งแต่ {vout_min_v} ถึง {vout_max_v} ไฟเข้า {vin_v}',
        'จ่ายไฟ {vout_v} ให้บอร์ด กินกระแส {load_a}',
        'LM317 ปรับได้ {vout_min_v!n} - {vout_max_v} จากหม้อแปลง {vin_v}',
        'วงจรจ่ายไฟคงที่ {vout_v}',
        'ขอภาคจ่ายไฟ {vout_v} จากแบต {vin_v}',
    ],
    'opamp_noninv': [
        'ขยายสัญญาณ {gain} ไฟเลี้ยง {supply_v}',
        'วงจรขยายแบบไม่กลับเฟส gain {gain}',
        'ออปแอมป์ขยาย {gain}',
        'ขยายสัญญาณเซนเซอร์ปรับได้ {gain_min!n} ถึง {gain_max}',
        'non-inverting amplifier {gain} ใช้ LM358 ไฟ {supply_v}',
        'อยากได้ตัวขยายสัญญาณ {gain}',
        'วงจรขยายปรับเกนได้ {gain_min!n}-{gain_max} ไฟ {supply_v}',
        'ขยายสัญญาณไมค์ {gain} จากไฟ {supply_v}',
        'op amp ขยาย {gain} ไม่กลับเฟส',
        'ทำบัฟเฟอร์ขยาย {gain} ให้ ADC ไฟ {supply_v}',
        'ขยายแรงดันจากเซนเซอร์ให้ใหญ่ขึ้น {gain}',
        'LM358 ขยายปรับได้ตั้งแต่ {gain_min} ถึง {gain_max}',
    ],
    'led': [
        'ต่อ LED สี{color} กับไฟ {supply_v}',
        'ไฟ LED {color} {led_a} ใช้ไฟ {supply_v}',
        'ตัวต้านทานสำหรับ LED สี{color} ไฟเลี้ยง {supply_v}',
        'วงจรไฟ LED แสดงสถานะ ไฟ {supply_v}',
        'LED {color} กระแส {led_a} จาก {supply_v}',
        'ต่อหลอด LED ให้สว่างกับไฟ {supply_v}',
        'อยากได้ไฟ LED สี{color} จากไฟ {supply_v}',
        'R จำกัดกระแส LED {led_a} ไฟ {supply_v}',
        'วงจร LED ง่ายๆ ไฟ {supply_v} สี{color}',
        'ไฟโชว์ LED {color} ต่อกับแบต {supply_v}',
        'LED indicator {led_a} {supply_v}',
        'ขับ LED สี{color} ด้วยไฟ {supply_v} ให้ได้ {led_a}',
    ],
    'unknown': [
        'ทำวงจรวิทยุ FM 100 MHz',
        'บัคคอนเวอร์เตอร์ 12V เป็น 5V 3A',
        'วงจรชาร์จแบตลิเธียม 4.2V',
        'ขยายเสียง class D 50W',
        'อินเวอร์เตอร์ 12V เป็น 220V',
        'ขยายสัญญาณแบบกลับเฟส 10 เท่า',
        'วงจร H-bridge กลับทางมอเตอร์',
        'วงจรนับเลขโชว์ 7-segment',
        'Arduino อ่านอุณหภูมิ',
        'วงจรรับสัญญาณรีโมท IR',
        'ตัวกรองความถี่ต่ำผ่าน 1 kHz',
        'boost converter 3.7V เป็น 5V',
        'วงจรตรวจจับควัน',
        'ขับรีเลย์ด้วยทรานซิสเตอร์',
        'วงจร ESP32 ต่อ WiFi',
        'โซลาร์ชาร์จเจอร์ MPPT',
        'วงจรเรียงกระแสบริดจ์ 12V',
        'วงจรขยายเสียงด้วย LM386',
        'เครื่องวัดระยะอัลตร้าโซนิก',
        'วงจรแปลงไฟบ้านเป็นไฟ DC',
    ],
}

COLOR_WORDS = {'red': 'แดง', 'yellow': 'เหลือง', 'green': 'เขียว', 'blue': 'น้ำเงิน', 'white': 'ขาว'}


def _g(v):
    return f'{v:g}'


def _volts(v, rng):
    return rng.choice([f'{_g(v)}V', f'{_g(v)} V', f'{_g(v)} โวลต์', f'{_g(v)} โวลท์', f'{_g(v)}v'])


def _freq(v, rng):
    ways = [f'{_g(v)} Hz', f'{_g(v)}Hz', f'{_g(v)} เฮิรตซ์']
    if v >= 1000:
        ways += [f'{_g(v / 1000)} kHz', f'{_g(v / 1000)}kHz', f'{_g(v / 1000)} กิโลเฮิรตซ์']
    if v <= 20:
        ways += [f'{_g(v)} ครั้งต่อวินาที', f'{_g(v)} ครั้ง/วินาที']
    return rng.choice(ways)


def _time(v, rng):
    ways = [f'{_g(v)} วินาที', f'{_g(v)} วิ', f'{_g(v)}s']
    if v < 1:
        ways = [f'{_g(v * 1000)} ms', f'{_g(v * 1000)} มิลลิวินาที', f'{_g(v)} วินาที']
    if v >= 60 and v % 60 == 0:
        ways += [f'{_g(v / 60)} นาที']
    return rng.choice(ways)


def _amps(v, rng):
    ways = [f'{_g(v)}A', f'{_g(v)} A', f'{_g(v)} แอมป์']
    if v < 1:
        ways += [f'{_g(v * 1000)}mA', f'{_g(v * 1000)} มิลลิแอมป์']
    return rng.choice(ways)


def _led(v, rng):
    ma = round(v * 1000, 6)
    return rng.choice([f'{_g(ma)}mA', f'{_g(ma)} mA', f'{_g(ma)} มิลลิแอมป์', f'{_g(v)}A'])


def _gain(v, rng):
    return rng.choice([f'{_g(v)} เท่า', f'{_g(v)}x', f'{_g(v)} เท่าตัว'])


RENDER = {'freq_hz': _freq, 'supply_v': _volts, 'vout_v': _volts, 'vout_min_v': _volts, 'vout_max_v': _volts,
          'vin_v': _volts, 'time_s': _time, 'load_a': _amps, 'led_a': _led, 'gain': _gain, 'gain_min': _gain,
          'gain_max': _gain,
          'duty': lambda v, rng: rng.choice([f'{_g(v * 100)}%', f'{_g(v * 100)} %', f'{_g(v * 100)} เปอร์เซ็นต์']),
          'color': lambda v, rng: COLOR_WORDS[v] if rng.random() < .85 else v}


def _values(circuit, fields, rng):
    """สุ่มค่าเฉพาะช่องที่แม่แบบพูดถึง ให้ผ่าน check_spec เสมอ"""
    c = rng.choice
    v = {}
    if circuit == '555_astable':
        v = {'freq_hz': c([0.5, 1, 2, 3, 5, 10, 20, 50, 100, 200, 440, 500, 1000, 2000, 5000, 10000, 20000]),
             'duty': c([0.6, 0.7, 0.75, 0.8, 0.9]), 'supply_v': c([5, 6, 9, 12])}
    elif circuit == '555_monostable':
        v = {'time_s': c([0.2, 0.5, 1, 2, 3, 5, 10, 15, 30, 60, 120, 300]), 'supply_v': c([5, 6, 9, 12])}
    elif circuit == '555_pwm':
        v = {'freq_hz': c([1000, 5000, 10000, 20000, 25000, 30000]), 'supply_v': c([6, 9, 12, 15]),
             'load_a': c([0.5, 1, 2, 3, 5])}
    elif circuit == 'lm317':
        if 'vout_v' in fields:
            v['vout_v'] = c([1.8, 2.5, 3.3, 5, 6, 9, 12, 15])
            top = v['vout_v']
        else:
            v['vout_min_v'] = c([1.25, 1.5, 2, 3, 5])
            v['vout_max_v'] = c([x for x in (9, 10, 12, 15, 20, 24) if x > v['vout_min_v'] + 1])
            top = v['vout_max_v']
        v['vin_v'] = c([x for x in (9, 12, 15, 18, 24, 30, 36) if top + 3 <= x <= 40])
        v['load_a'] = c([0.1, 0.3, 0.5, 1, 1.5])
    elif circuit == 'opamp_noninv':
        v = {'gain': c([2, 3, 5, 10, 11, 20, 21, 50, 100]), 'gain_min': c([1, 2, 5]),
             'gain_max': c([10, 11, 20, 50, 100]), 'supply_v': c([5, 9, 12, 15])}
    elif circuit == 'led':
        v = {'supply_v': c([5, 6, 9, 12, 24]), 'led_a': c([0.005, 0.01, 0.015, 0.02, 0.025]), 'color': c(list(COLOR_WORDS))}
    return {k: x for k, x in v.items() if k in fields}


SLOT = re.compile(r'\{(\w+)(!n)?\}')


def _typo(text, rng):
    """ลบอักษรไทยหนึ่งตัวในคำ (ไม่แตะตัวเลขและหน่วย ซึ่งอยู่ในช่อง)"""
    spots = [i for i, ch in enumerate(text) if 'ก' <= ch <= '๎']
    if len(spots) < 6:
        return text
    i = rng.choice(spots)
    return text[:i] + text[i + 1:]


def render(template, values, rng):
    pieces, last = [], 0
    for m in SLOT.finditer(template):
        literal = template[last:m.start()]
        pieces.append(_typo(literal, rng) if rng.random() < .08 else literal)
        key, bare = m.group(1), m.group(2)
        pieces.append(_g(values[key]) if bare else RENDER[key](values[key], rng))
        last = m.end()
    pieces.append(template[last:])
    text = ''.join(pieces)
    return text.replace(' ', '') if rng.random() < .12 else text


def want_of(circuit, values):
    if circuit == 'unknown':
        return {'circuit': 'unknown'}
    return {'circuit': circuit, **{k: values.get(k) for k in CIRCUITS[circuit]['fields']}}


def row(text, want, source, template=None):
    out = {'task': 'design', 'source': source, 'text': text, 'want': want,
           'messages': design_messages(text) + [{'role': 'assistant', 'content': design_answer(want)}]}
    if template:
        out['template'] = template
    return out


def design_rows(rng, count, split):
    """split train/val ใช้แม่แบบลำดับที่หาร 5 ไม่ลงตัว test ใช้เฉพาะลำดับที่หาร 5 ลงตัว"""
    rows = []
    for _ in range(count):
        circuit = 'unknown' if rng.random() < UNKNOWN_SHARE else rng.choice(list(CIRCUITS))
        choices = [i for i in range(len(SENTENCES[circuit])) if (i % 5 == 0) == (split == 'test')]
        i = rng.choice(choices)
        template = SENTENCES[circuit][i]
        fields = {m.group(1) for m in SLOT.finditer(template)}
        values = _values(circuit, fields, rng)
        text = render(template, values, rng) if circuit != 'unknown' else render(template, {}, rng)
        rows.append(row(text, want_of(circuit, values), 'synthetic', f'{circuit}/{i}'))
    return rows


# ---------- ชุดทดสอบสำนวนคน ----------
# ผู้ใช้ให้ผู้พัฒนาเขียนเอง (17 ธ.ค. 2569: "นายเขียนเลย") จึงเป็นสำนวนที่ผู้พัฒนาเลียนแบบนักศึกษา ไม่ใช่นักศึกษาเขียนจริง
# เขียนโดยไม่ใช้รูปประโยคใน SENTENCES (test ตรวจซ้ำ) เฉลยเฉพาะช่องที่ประโยคบอก ช่องอื่นเป็น null ให้เว็บเดา
HUMAN = [
    ('อยากให้ไฟ LED กะพริบวินาทีละครั้ง ใช้ถ่าน 9 โวลต์', '555_astable', {'freq_hz': 1, 'supply_v': 9}),
    ('ต้องการสัญญาณ 1kHz จาก 555 ไฟ 5V', '555_astable', {'freq_hz': 1000, 'supply_v': 5}),
    ('ทำไฟวับๆ 3 ครั้งต่อวิ แบต 12V', '555_astable', {'freq_hz': 3, 'supply_v': 12}),
    ('ช่วยทำ oscillator 50 Hz ให้หน่อยครับ', '555_astable', {'freq_hz': 50}),
    ('ไฟกระพริบติด 70% ดับ 30% ความถี่ 2 Hz', '555_astable', {'freq_hz': 2, 'duty': 0.7}),
    ('clock 10kHz ไฟเลี้ยง 5 โวลต์ duty 60%', '555_astable', {'freq_hz': 10000, 'duty': 0.6, 'supply_v': 5}),
    ('อยากได้ไฟติดดับทุกๆ 0.5 วินาที', '555_astable', {'freq_hz': 2}),
    ('กดสวิตช์ครั้งเดียวให้ buzzer ดัง 5 วินาที', '555_monostable', {'time_s': 5}),
    ('ไฟบันไดติดค้าง 30 วิแล้วดับ ใช้ไฟ 12V', '555_monostable', {'time_s': 30, 'supply_v': 12}),
    ('อยากได้ตัวหน่วง 2 นาที', '555_monostable', {'time_s': 120}),
    ('พัลส์เดียวยาว 200 มิลลิวินาที จาก 555', '555_monostable', {'time_s': 0.2}),
    ('timer 555 นับ 1 นาทีแล้วตัด ไฟ 9V', '555_monostable', {'time_s': 60, 'supply_v': 9}),
    ('กดแล้วให้ไฟเตือนติด 10 วินาที ไฟ 5 โวลต์', '555_monostable', {'time_s': 10, 'supply_v': 5}),
    ('อยากปรับรอบมอเตอร์ 12 โวลต์ 2 แอมป์ได้', '555_pwm', {'supply_v': 12, 'load_a': 2}),
    ('ทำวงจรหรี่ความเร็วพัดลมคอม 12V', '555_pwm', {'supply_v': 12}),
    ('มอเตอร์ 15V กินไฟ 3A อยากคุมความเร็วด้วย 555', '555_pwm', {'supply_v': 15, 'load_a': 3}),
    ('PWM 20kHz สำหรับมอเตอร์ DC เล็กๆ 6V', '555_pwm', {'freq_hz': 20000, 'supply_v': 6}),
    ('ปรับสปีดมอเตอร์รถบังคับ 7.4V 1.5A', '555_pwm', {'supply_v': 7.4, 'load_a': 1.5}),
    ('คุมความเร็วปั๊มลมด้วย pwm 10 กิโลเฮิรตซ์', '555_pwm', {'freq_hz': 10000}),
    ('ต้องการไฟ 3.3V เลี้ยง ESP8266 จากอะแดปเตอร์ 9 โวลต์', 'lm317', {'vout_v': 3.3, 'vin_v': 9}),
    ('แหล่งจ่ายไฟปรับได้ 1.25V ถึง 15V ใช้หม้อแปลง 18V', 'lm317', {'vout_min_v': 1.25, 'vout_max_v': 15, 'vin_v': 18}),
    ('อยากได้ไฟ 5 โวลต์ 1 แอมป์ จาก 12V', 'lm317', {'vout_v': 5, 'load_a': 1, 'vin_v': 12}),
    ('ลดไฟ 24V ลงมาเหลือ 12V', 'lm317', {'vout_v': 12, 'vin_v': 24}),
    ('ภาคจ่ายไฟทดลอง ปรับได้ 3 ถึง 12 โวลต์', 'lm317', {'vout_min_v': 3, 'vout_max_v': 12}),
    ('LM317 ทำไฟ 9V', 'lm317', {'vout_v': 9}),
    ('จ่ายไฟ 6V ให้เซอร์โว จากแบต 12 โวลต์ 500mA', 'lm317', {'vout_v': 6, 'vin_v': 12, 'load_a': 0.5}),
    ('ขยายสัญญาณจากเซนเซอร์อุณหภูมิ 5 เท่า', 'opamp_noninv', {'gain': 5}),
    ('ไมค์สัญญาณเบา อยากขยาย 100 เท่า ไฟ 9V', 'opamp_noninv', {'gain': 100, 'supply_v': 9}),
    ('LM358 ขยายแรงดันปรับเกนได้ 1-20 เท่า', 'opamp_noninv', {'gain_min': 1, 'gain_max': 20}),
    ('ทำวงจร buffer ขยาย 1 เท่า ไฟเลี้ยง 5V', 'opamp_noninv', {'gain': 1, 'supply_v': 5}),
    ('ขยายสัญญาณ x20 ไม่กลับเฟส', 'opamp_noninv', {'gain': 20}),
    ('อยากได้แอมป์ขยายเกน 11 ใช้ไฟ 12 V', 'opamp_noninv', {'gain': 11, 'supply_v': 12}),
    ('ต่อ LED สีฟ้ากับ USB 5V ต้องใช้ R เท่าไร', 'led', {'color': 'blue', 'supply_v': 5}),
    ('LED แดงกับถ่าน 9V กระแส 15mA', 'led', {'color': 'red', 'supply_v': 9, 'led_a': 0.015}),
    ('ไฟ LED สีเหลือง 20 มิลลิแอมป์ ไฟ 12V', 'led', {'color': 'yellow', 'led_a': 0.02, 'supply_v': 12}),
    ('อยากให้ LED เขียวติดจากไฟ 24 โวลต์', 'led', {'color': 'green', 'supply_v': 24}),
    ('หลอด LED ขาวต่อไฟ 5V', 'led', {'color': 'white', 'supply_v': 5}),
    ('LED โชว์ว่าเปิดเครื่อง ไฟ 12V', 'led', {'supply_v': 12}),
    ('วงจรแปลงไฟบ้าน 220V เป็น 5V', 'unknown', {}),
    ('อยากทำเครื่องขยายเสียง 100 วัตต์', 'unknown', {}),
    ('วงจรรับวิทยุ AM', 'unknown', {}),
    ('ชาร์จแบต 18650 ด้วยแผงโซลาร์', 'unknown', {}),
    ('ขยายสัญญาณแบบกลับเฟส 5 เท่า', 'unknown', {}),
    ('วงจรสตาร์ทมอเตอร์ 3 เฟส', 'unknown', {}),
]


def human_rows():
    return [row(text, want_of(c, v), 'human') for text, c, v in HUMAN]


if __name__ == '__main__':
    for r in design_rows(random.Random(0), 12, 'train'):
        print(r['text'], '→', r['messages'][2]['content'])
