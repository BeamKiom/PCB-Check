"""ตรวจระยะวางอุปกรณ์ประกอบรอบ IC (spec 4.3): C ข้างขาไฟ และไดโอด/ตัวเหนี่ยวนำของตัวแปลงไฟแบบสวิตชิ่ง
ระยะ = ระยะตรงระหว่างจุดกลางขาบนเส้นเดียวกัน ไม่เกิน ok mm ถือว่าผ่าน เกินนั้นเตือน"""
import math
import re

from .circuits import _Board, _nets
from .wiring import Advice

IC = re.compile(r'^(U|IC)\d', re.I)
CAP = re.compile(r'^C\d', re.I)
HALF = 1.0  # ครึ่งความกว้างกรอบที่ชี้ขา (mm)


def _box(at):
    return (at[0] - HALF, at[1] - HALF, at[0] + HALF, at[1] + HALF)


def _label(pin):
    return pin.func or pin.number


def check_placement(net_pins, roles, circuits, good=5, ok=15, switch_ok=10):
    """ok: เกณฑ์ C ข้างขาไฟของ IC ทั่วไป, switch_ok: เกณฑ์ไดโอด/ตัวเหนี่ยวนำของตัวแปลงไฟแบบสวิตชิ่ง (ต้องใกล้กว่า)
    คืน ([Advice] ของคู่ที่ไกลเกิน, จำนวนคู่ที่ผ่าน, [เรื่องที่ไม่ได้ตรวจ])"""
    b = _Board(net_pins, roles)
    advice, passed, no_position = [], 0, set()

    def judge(part, part_pin, ic, ic_pin, what, limit):
        nonlocal passed
        d = math.dist(part_pin.at, ic_pin.at)
        if d <= limit:
            passed += 1
        else:
            advice.append(Advice('placement', (part, ic), [_box(part_pin.at), _box(ic_pin.at)],
                                 f'{part} อยู่ห่าง{what}ขา {_label(ic_pin)} ของ {ic} {d:.0f} mm (ควรไม่เกิน {limit:g} mm)'))

    # 1) C ลงกราวด์ที่อยู่บนเส้นไฟเดียวกับขาของ IC: ต่อ IC ต่อเส้น ดูคู่ที่ใกล้ที่สุดคู่เดียว
    caps = {}
    for ref, pins in b.by_ref.items():
        if CAP.match(ref) and len({n for _, n in pins}) == 2 and any(b.ground(n) for _, n in pins):
            for p, net in pins:
                if not b.ground(net):
                    caps.setdefault(net, []).append(p)
    for ref, pins in sorted(b.by_ref.items()):
        if not IC.match(ref):
            continue
        for net in sorted({n for _, n in pins if roles.get(n) == 'power' and n in caps}):
            mine = [p for p, n in pins if n == net]
            if any(p.at is None for p in mine + caps[net]):
                no_position.add(ref)
                continue
            d, cap_pin, ic_pin = min((math.dist(c.at, p.at), c, p) for c in caps[net] for p in mine)
            judge(cap_pin.ref, cap_pin, ref, ic_pin, '', ok)

    # 2) ไดโอดและตัวเหนี่ยวนำบนเส้นสวิตช์ของตัวแปลงไฟแบบ step-down / step-up
    for ref, pins in sorted(b.by_ref.items()):
        entry = circuits.match(pins[0][0].value)
        if not entry or entry['kind'] not in ('power_buck', 'power_boost'):
            continue
        sw = _nets(entry, pins).get('sw')
        ic_pin = next((p for p, n in pins if n == sw), None)
        if not sw or not ic_pin:
            continue
        for other in sorted(net_pins.get(sw, ()), key=lambda p: p.ref):
            if re.match(r'^(D|L)\d', other.ref, re.I):
                if other.at is None or ic_pin.at is None:
                    no_position.add(ref)
                else:
                    judge(other.ref, other, ref, ic_pin, 'จาก', switch_ok)
    skipped = [f'ระยะวางของ {", ".join(sorted(no_position))}: ไฟล์ไม่มีตำแหน่งขา'] if no_position else []
    return advice, passed, skipped
