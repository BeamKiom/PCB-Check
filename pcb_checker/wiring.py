"""ตรวจการต่อวงจรเบื้องต้นตามหลักทั่วไป (spec 4.7) ใช้ตารางอุปกรณ์ ไม่ใช้โมเดล ผลเป็นข้อแนะนำสำเร็จรูป"""
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from .parts import pin_role

CAP = re.compile(r'^C\d', re.I)
RES = re.compile(r'^R\d', re.I)
DIODE = re.compile(r'^D\d', re.I)
RELAY_REF = re.compile(r'^(K|RL|RLY|RELAY)\d', re.I)
# ขาขดลวดของรีเลย์ที่รู้จัก: SRD ของ Songle/Sanyou ขา 1 COM, 2 กับ 5 ขดลวด, 3 NC, 4 NO (ตรงกับ footprint ของ KiCad และ EasyEDA)
RELAY_COILS = ((re.compile(r'SRD|SANYOU', re.I), ('2', '5')),)
LIMITS = Path(__file__).with_name('limits.json')


@dataclass
class Advice:
    rule: str
    refs: tuple
    boxes: list = field(default_factory=list)
    text: str = ''


def _parts(net_pins):
    """{ref: [(Pin, ชื่อเส้น)]}"""
    out = {}
    for net, pins in net_pins.items():
        for p in pins:
            out.setdefault(p.ref, []).append((p, net))
    return out


def check_wiring(net_pins, roles, table, boxes, off=None):
    """net_pins: {ชื่อเส้น: [Pin]} roles: {ชื่อเส้น: power/ground/signal} boxes: {ref: กรอบ}
    คืน ([Advice], [เรื่องที่ไม่ได้ตรวจพร้อมเหตุผล])"""
    if off is None:
        off = json.loads(LIMITS.read_text(encoding='utf-8')).get('wiring_off', [])
    parts = _parts(net_pins)
    advice, skipped = [], []

    def add(rule, ref, text):
        if rule not in off:
            advice.append(Advice(rule, (ref,), [boxes[ref]] if ref in boxes else [], text))

    def is_ground(net):
        return roles.get(net) == 'ground'

    def cap_to_ground(net):
        for p in net_pins.get(net, ()):
            if CAP.match(p.ref) and any(is_ground(n) for q, n in parts[p.ref] if q.number != p.number):
                return True
        return False

    def fed_directly(net):
        """เส้นนี้มีแหล่งจ่ายหรือขาออก regulator ในตาราง หรือไม่มีตัวต้านทานเลย
        (เส้นสถานะที่มีแค่ pull-up เช่น power-good จึงไม่นับว่าเป็นไฟตรง)"""
        pins = net_pins.get(net, ())
        if not any(RES.match(p.ref) for p in pins):
            return True
        for p in pins:
            part = table.match(p.value)
            if part and part.kind in ('source', 'regulator') and pin_role(part, p) == 'out':
                return True
        return False

    for ref in sorted(parts):
        pins = parts[ref]
        value = pins[0][0].value
        part = table.match(value)
        if part is None:
            continue
        nets = {}
        for p, net in pins:
            role = pin_role(part, p)
            if role:
                nets.setdefault(role, net)
        name = f'{ref} ({value})'
        if part.kind == 'regulator':
            if 'in' not in nets or 'out' not in nets:
                skipped.append(f'การต่อของ {name}: ไม่รู้ว่าขาไหนเป็นขาเข้า/ขาออก')
                continue
            if nets['in'] == nets['out']:
                add('reg_pins', ref, f'{name} ขาเข้ากับขาออกต่ออยู่เส้นเดียวกัน ให้ตรวจลายรอบตัวนี้')
            if 'gnd' in nets and not is_ground(nets['gnd']):
                add('reg_pins', ref, f'{name} ขา GND ไม่ได้ต่อกับกราวด์ ให้ต่อขา GND ลงกราวด์')
            for need, side, th in (('in_cap', 'in', 'เข้า'), ('out_cap', 'out', 'ออก')):
                if need in part.needs and nets['in'] != nets['out'] and not cap_to_ground(nets[side]):
                    add('reg_caps', ref, f'{name} ไม่มีตัวเก็บประจุลงกราวด์ที่ขา{th} datasheet แนะนำให้ใส่')
        elif part.kind == 'led' and 'series_r' in part.needs:
            if 'a' not in nets or 'k' not in nets:
                skipped.append(f'การต่อของ {name}: ไม่รู้ว่าขาไหนเป็นขา A/K')
            elif roles.get(nets['a']) == 'power' and is_ground(nets['k']) and fed_directly(nets['a']):
                add('led_no_r', ref, f'{name} ต่อจาก {nets["a"]} ลงกราวด์ตรง ๆ ไม่มีตัวต้านทานจำกัดกระแส ให้ใส่ตัวต้านทานอนุกรม')
        elif part.kind == 'polar_cap':
            if '+' not in nets or '-' not in nets:
                skipped.append(f'ขั้วของ {name}: ไม่รู้ว่าขาไหนเป็นขา +/−')
            elif is_ground(nets['+']) and roles.get(nets['-']) == 'power':
                add('cap_polarity', ref, f'{name} ใส่กลับขั้ว ขา + ต่อกราวด์ ขา − ต่อ {nets["-"]} ให้กลับด้าน')
    for ref in sorted(parts):
        if RELAY_REF.match(ref):
            _relay(ref, parts[ref], parts, add, skipped)
    return advice, skipped


def _relay(ref, pins, parts, add, skipped):
    """ขดลวดรีเลย์ต้องมีไดโอดคร่อม ไม่งั้นตอนตัดไฟจะเกิดแรงดันพุ่งย้อน"""
    value = pins[0][0].value
    coil = [n for p, n in pins if 'COIL' in (p.func or '').upper() or (p.func or '').upper() in ('A1', 'A2')]
    if len(coil) != 2:
        numbers = next((c for rx, c in RELAY_COILS if rx.search(value or '')), None)
        coil = [n for p, n in pins if numbers and p.number in numbers]
    name = f'{ref} ({value})'
    if len(coil) != 2:
        skipped.append(f'ไดโอดคร่อมขดลวด {name}: ไม่รู้ว่าขาไหนเป็นขดลวด')
        return
    if coil[0] == coil[1]:
        return
    for other, others in parts.items():
        if DIODE.match(other) and {n for _, n in others} == set(coil):
            return
    add('relay_diode', ref, f'{name} ไม่มีไดโอดคร่อมขดลวดรีเลย์ ตอนตัดไฟขดลวดจะเกิดแรงดันพุ่งย้อน ทำให้สวิตช์หรือทรานซิสเตอร์ที่ขับ'
                            'สึกหรือเสีย ให้ใส่ไดโอด เช่น 1N4148 หรือ 1N4007 คร่อมขดลวด หันขีด (แคโทด) ไปทางไฟบวก')
