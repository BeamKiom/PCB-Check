"""ติดเฉลยหน้าที่ของเส้นจากชนิดขาที่คนออกแบบ symbol ใส่ไว้ใน KiCad

คืน None เมื่อหลักฐานไม่พอหรือขัดกัน เส้นแบบนั้นถูกตัดทิ้ง ไม่เดา
"""
import re

GROUND = re.compile(r'(?<![A-Z])([ADPS]?GND[ADPS]?|GROUND|VSS[A-Z]?|EPAD)(?![A-Z])', re.I)
SUPPLY = re.compile(
    r'(?<![A-Z0-9])(V(CC|DD|IN|OUT|BUS|BAT|SYS|REF|MOT|PP|EE|IO|M|S)[A-Z]{0,3}\d*|[+-]?\d+V\d*|[+-]?\d*V\d+'
    r'|[+-]?\d+\.\d+V|V?BATT?[+-]?|LIPO|PWR|POWER|VPWR|AVCC|AVDD|DVDD|IOVDD)(?![A-Z])', re.I)
# ชื่อที่เป็นไฟเลี้ยงล้วน ไม่มีคำอื่นต่อท้าย เช่น +3V3, /Power/VBUS
PURE_SUPPLY = re.compile(
    r'^(.*/)?([+]\d+(\.\d+)?V\d*|[+]\d*V\d+|\d+V\d*|[+]?V(CC|DD|BUS|BAT|SYS|IN)A?|[+]BATT)$', re.I)
SWITCH = re.compile(r'^(V?SW\d?|LX\d?|PHASE|PH)(_\w+)?$', re.I)
DRIVER_OUT = re.compile(r'^([A-D]?OUT[A-D]?\d?[+-]?|O\d[AB]?|[UVW]|M[AB]\d|LED[_A-Z]*|SPK\w*|OUT[PN])(_\w+)?$', re.I)
# ขาวัดกระแส: บางเส้นมีกระแสโหลดไหลผ่าน บางเส้นไม่มี บอกจาก symbol ไม่ได้
CURRENT_SENSE = re.compile(r'(I_?SEN|ISNS|^CS[PN+-]|SENSE)', re.I)
SIGNAL_TYPES = {'input', 'output', 'bidirectional', 'tri_state', 'open_collector', 'open_emitter'}
# ขาภายในชิปที่ symbol จัดเป็นขาไฟ แต่ไม่ใช่รางไฟที่จ่ายให้วงจร
INTERNAL = re.compile(r'(VCP|^CP|^CN|^C\d?[+-]|VCAP|VREF|^REF|BST|BOOT|REGOUT)', re.I)
HEAVY = re.compile(r'^(F|BT|PS|RLY|K|M)\d')


def label(name, pins):
    """pins: [{ref, number, value, func, type}]"""
    types = [(p['type'].split('+')[0], p['func'], p['ref']) for p in pins]
    powered = [f for t, f, _ in types if t in ('power_in', 'power_out')]
    ground_pins = [bool(GROUND.search(f)) for f in powered]
    short = name.rsplit('/', 1)[-1]

    if GROUND.search(short):
        return 'ground' if not powered or any(ground_pins) else None
    if powered:
        if any(ground_pins) or any(INTERNAL.search(f) for f in powered):
            return None
        # ขาไฟขาเดียวกับตัวเก็บประจุเท่านั้น คือจุดกรองภายในชิป ไม่ใช่รางไฟ
        if len(powered) == 1 and not PURE_SUPPLY.match(name) and all(
                t in ('power_in', 'power_out') or r.startswith('C') for t, _, r in types):
            return None
        return 'power'
    if PURE_SUPPLY.match(name):
        return 'power'
    if any(SWITCH.match(f) for _, f, _ in types) and any(re.match(r'L\d', r) for *_, r in types):
        return 'power'
    # ไม่มีขาไฟเลย: เป็นสัญญาณได้ต่อเมื่อมี IC ต่ออยู่และไม่มีอะไรส่อว่าเป็นไฟ
    chips = [f for t, f, r in types if t in SIGNAL_TYPES and re.match(r'(U|IC)\d', r)]
    if not chips or len(pins) < 2:
        return None
    if re.search(r'(^|_)(RAW|VPP)$', short, re.I):
        return None
    if any(SUPPLY.search(f) or DRIVER_OUT.match(f) or SWITCH.match(f)
           or CURRENT_SENSE.search(f) for _, f, _ in types):
        return None
    if any(HEAVY.match(r) or re.match(r'L\d', r) for *_, r in types):
        return None
    return 'signal'


def keyword_rule(name):
    """กฎจับคำที่ใช้เป็นคู่เทียบ เห็นแค่ชื่อเส้น"""
    if GROUND.search(name or ''):
        return 'ground'
    return 'power' if SUPPLY.search(name or '') else 'signal'
