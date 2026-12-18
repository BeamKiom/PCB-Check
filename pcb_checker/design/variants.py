"""แบบของแต่ละวงจร (เอกสารออกแบบ 2026-12-18): รายชื่อ แบบที่ใช้กับสเปกได้ และการสุ่มแบบ"""
import random
import re

from .layout import LAYOUTS

# วงจร → {แบบ: (ชื่อบนปุ่ม, ชื่อวงจรภาษาไทย, ชื่อในไฟล์ KiCad/EasyEDA)} แบบแรกคือแบบเดิมเสมอ
VARIANTS = {
    '555_astable': {
        'std': ('มาตรฐาน', 'วงจรกำเนิดความถี่ 555', '555 astable oscillator'),
        'alt': ('ไฟ 2 ดวงสลับกัน', 'ไฟกะพริบสลับ 2 ดวง 555', '555 alternating two-LED flasher'),
        'speed': ('ปรับความเร็วได้', 'ไฟกะพริบ 555 ปรับความเร็วได้', '555 astable with adjustable speed')},
    '555_monostable': {
        'std': ('รับสัญญาณเริ่ม', 'วงจรตั้งเวลา 555', '555 monostable timer'),
        'button': ('ปุ่มกด', 'วงจรตั้งเวลา 555 แบบปุ่มกด', '555 push-button timer'),
        'button_adj': ('ปุ่มกด + ปรับเวลา', 'วงจรตั้งเวลา 555 แบบปุ่มกด ปรับเวลาได้', '555 push-button timer with adjustable time')},
    '555_pwm': {
        'std': ('ขับมอเตอร์', 'วงจร PWM ปรับความเร็วมอเตอร์', '555 PWM motor speed control'),
        'strip': ('หรี่ไฟ LED เส้น', 'วงจร PWM หรี่ไฟ LED เส้น', '555 PWM LED strip dimmer')},
    'lm317': {
        'std': ('LM317', 'ภาคจ่ายไฟปรับได้ LM317', 'LM317 adjustable supply'),
        'protect': ('LM317 + ไดโอดป้องกัน', 'ภาคจ่ายไฟ LM317 มีไดโอดป้องกัน', 'LM317 supply with protection diodes'),
        '78xx': ('LM78xx', 'ภาคจ่ายไฟแรงดันคงที่ LM78xx', 'LM78xx fixed supply'),
        'ac78xx': ('หม้อแปลง + LM78xx', 'ภาคจ่ายไฟจากหม้อแปลง บริดจ์ และ LM78xx', 'Transformer-fed LM78xx supply')},
    'opamp_noninv': {
        'std': ('มาตรฐาน', 'วงจรขยายแบบไม่กลับเฟส LM358', 'LM358 non-inverting amplifier'),
        'buffer': ('มีบัฟเฟอร์ขาออก', 'วงจรขยาย LM358 มีบัฟเฟอร์ขาออก', 'LM358 amplifier with output buffer')},
    'led': {
        'std': ('ดวงเดียว', 'ไฟ LED', 'LED with series resistor'),
        'triple': ('3 ดวงขนาน', 'ไฟ LED 3 ดวงขนาน', 'Three LEDs in parallel'),
        'button': ('มีปุ่มกด', 'ไฟ LED กดปุ่มแล้วติด', 'LED with push button')},
}

# คำในประโยค → แบบที่ควรเลือก (ใช้เฉพาะตอนระบบเลือกให้ ผู้ใช้กดเลือกแบบเองได้ทุกแบบ)
HINTS = {
    '555_astable': ((r'สลับ', {'alt'}), (r'ปรับ(ความเร็ว|ความถี่|จังหวะ)?ได้|หมุนปรับ', {'speed'})),
    '555_monostable': ((r'ปรับเวลา|ปรับได้', {'button_adj'}), (r'ปุ่ม|สวิตช์|กด', {'button', 'button_adj'})),
    '555_pwm': ((r'มอเตอร์|พัดลม|motor', {'std'}), (r'หรี่|ไฟเส้น|led', {'strip'})),
    'lm317': ((r'หม้อแปลง|\bac\b|ไฟสลับ', {'ac78xx'}), (r'317', {'std', 'protect'}), (r'78\d\d', {'78xx', 'ac78xx'}),
              (r'อะแดปเตอร์|adapter|แบต|ถ่าน', {'std', 'protect', '78xx'})),
    'opamp_noninv': ((r'บัฟเฟอร์|buffer', {'buffer'}),),
    'led': ((r'3\s*ดวง|สามดวง', {'triple'}), (r'ปุ่ม|สวิตช์|กด', {'button'})),
}


def options(spec):
    """แบบที่ใช้กับสเปกนี้ได้ เรียงตามตาราง (สเปกก่อนเติมค่าที่เดา จะได้รู้ว่าผู้ใช้บอกอะไรมาเองบ้าง)"""
    from . import MAX_ERROR
    from .spec import check_spec
    from .values import pick
    c = check_spec(spec)
    if c.problem:
        return []
    out = []
    for v in VARIANTS[c.spec['circuit']]:
        if v == 'ac78xx' and 'vin_v' not in c.guessed:   # ผู้ใช้บอกไฟเข้าเป็น DC มาแล้ว
            continue
        p = pick(c.spec, v)
        if p and (p.error is None or abs(p.error) <= MAX_ERROR):
            out.append(v)
    return out


def choose(circuit, keys, text='', last=None, rng=random):
    """สุ่ม (แบบ, ผัง) จากแบบที่ใช้ได้ คำในประโยคช่วยจำกัดแบบ และไม่ซ้ำหน้าตาล่าสุด (last)"""
    for pattern, wanted in HINTS[circuit]:
        if re.search(pattern, text, re.I) and wanted & set(keys):
            keys = [k for k in keys if k in wanted]
            break
    return rng.choice([(k, n) for k in keys for n in range(LAYOUTS) if (k, n) != last])
