"""อ่านค่าอุปกรณ์จากชื่อ (10k, 4k7, 104, 4.7uF/25V) และแรงดันจากชื่อเส้น (+5V, 3V3)
อ่านไม่ออกคืน None เสมอ ไม่เดา"""
import math
import re

_OHM = re.compile(r'^(\d+(?:\.\d+)?)\s*(MEG|[RKM]|)(\d*)\s*(?:Ω|OHMS?)?(?:$|[\s/%,;(])', re.I)
_OHM_MULT = {'': 1, 'R': 1, 'K': 1e3, 'M': 1e6, 'MEG': 1e6}
_FARAD = re.compile(r'^(\d+(?:\.\d+)?)\s*([PNUµμM])(\d*)\s*F?(?:$|[\s/%,;(])', re.I)
_FARAD_MULT = {'P': 1e-12, 'N': 1e-9, 'U': 1e-6, 'µ': 1e-6, 'μ': 1e-6, 'M': 1e-3}
_CODE = re.compile(r'^(\d)(\d)(\d)(?:[JKMZ])?$')  # รหัสตัวเลข 3 ตัวบนตัวเก็บประจุ หน่วย pF
_VOLTS = re.compile(r'(?<![A-Z0-9.])([+-]?)(\d+(?:\.\d+)?)V(\d*)(?![A-Z])')
E24 = (1.0, 1.1, 1.2, 1.3, 1.5, 1.6, 1.8, 2.0, 2.2, 2.4, 2.7, 3.0, 3.3, 3.6, 3.9, 4.3, 4.7, 5.1, 5.6, 6.2, 6.8, 7.5, 8.2, 9.1)


def parse_value(text, unit):
    """unit: 'ohm' หรือ 'farad' คืนค่าในหน่วย SI หรือ None"""
    text = (text or '').strip()
    if not text:
        return None
    if unit == 'ohm':
        m = _OHM.match(text)
        if not m:
            return None
        mult = _OHM_MULT[m[2].upper()]
        return _join(m[1], m[3], mult)
    if unit == 'farad':
        if m := _CODE.match(text):
            return (int(m[1]) * 10 + int(m[2])) * 10 ** int(m[3]) * 1e-12
        m = _FARAD.match(text)
        if not m:
            return None
        return _join(m[1], m[3], _FARAD_MULT[m[2] if m[2] in 'µμ' else m[2].upper()])
    raise ValueError(unit)


def _join(whole, frac, mult):
    """4k7: ตัวเลขหลังตัวคูณคือทศนิยม"""
    if frac and '.' in whole:
        return None
    return float(f'{whole}.{frac}' if frac else whole) * mult


def volts_from_name(name):
    """แรงดันที่ชื่อเส้นบอก เช่น +5V, 3V3, VCC_3.3V คืน None ถ้าชื่อไม่ได้บอก"""
    m = _VOLTS.search((name or '').upper())
    if not m:
        return None
    if m[3] and '.' in m[2]:
        return None
    volts = float(f'{m[2]}.{m[3]}' if m[3] else m[2])
    return -volts if m[1] == '-' else volts


def nearest_e24(value):
    """ค่ามาตรฐาน E24 ที่ใกล้ที่สุด (เทียบแบบสัดส่วน)"""
    decade = 10 ** math.floor(math.log10(value))
    options = [v * decade for v in E24] + [10 * decade]
    return round(min(options, key=lambda v: abs(math.log(v / value))), 9)
