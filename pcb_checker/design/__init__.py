"""ออกแบบวงจรจากประโยค: สเปก → เลือกค่า → แม่แบบ → ตรวจซ้ำด้วยตัวคำนวณเดิม → ไฟล์ KiCad / SVG"""
from dataclasses import dataclass, field
from functools import lru_cache

from ..circuits import CircuitTable, _gain, find_circuits, fmt
from ..parts import Table
from ..values import parse_value
from ..wiring import check_wiring
from .templates import net_pins

MATCH = 0.005   # ค่าที่ตัวคำนวณเดิมได้ต้องคลาดจากตัวออกแบบไม่เกิน 0.5%
CHECKER_VF = 2.0   # ตัวคำนวณ LED เดิมคิดแรงดันตก 2 V เสมอ


@dataclass
class Verified:
    ok: bool
    text: str
    advice: list = field(default_factory=list)


@lru_cache(maxsize=1)
def _tables():
    return CircuitTable.load(), Table.load()


def roles_of(nets):
    return {n: 'ground' if n == 'GND' else 'power' if n.startswith('+') else 'signal' for n in nets}


def _close(a, b):
    return a is not None and b is not None and abs(a - b) <= MATCH * abs(b)


def verify(t, picked, spec):
    """ส่งวงจรที่ออกแบบเข้าตัวคำนวณเดิม ค่าต้องตรงกับที่ตัวออกแบบบอก และต้องไม่มีข้อแนะนำการต่อวงจร"""
    circuits, parts = _tables()
    nets = net_pins(t)
    roles = roles_of(nets)
    main = 'D1' if t.circuit == 'led' else 'U1'
    found = next((f for f in find_circuits(nets, roles, circuits) if f.ref == main), None)
    advice = [a.text for a in check_wiring(nets, roles, parts, {})[0]]
    if not found or not found.calc:
        return Verified(False, 'ตัวคำนวณเดิมอ่านวงจรนี้ไม่ออก' + (f': {found.note}' if found and found.note else ''), advice)
    calc, a, c = found.calc, picked.actual, t.circuit
    if c in ('555_astable', '555_pwm'):
        ok = _close(calc.value, a['freq_hz'])
    elif c == '555_monostable':
        ok = _close(calc.value, a['time_s'])
    elif c == 'lm317':
        ok = _close(calc.value, a['vout_v']) if 'vout_v' in a else \
            fmt(a['vout_min_v'], 'V') in calc.text and fmt(a['vout_max_v'], 'V') in calc.text
    elif c == 'opamp_noninv':
        ok = ('บัฟเฟอร์' in calc.text) if a.get('gain') == 1 else _close(calc.value, a['gain']) if 'gain' in a else \
            _gain(a['gain_min'], a['gain_max']) in calc.text
    else:
        ok = _close(calc.value, (spec['supply_v'] - CHECKER_VF) / parse_value(picked.values['R1'], 'ohm'))
    text = ('✅ ตัวคำนวณเดิมได้ค่าตรงกัน: ' if ok else '⚠ ตัวคำนวณเดิมได้ค่าไม่ตรง: ') + calc.text
    return Verified(ok and not advice, text, advice)
