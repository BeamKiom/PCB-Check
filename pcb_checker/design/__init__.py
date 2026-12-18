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


MAX_ERROR = .25  # คลาดจากที่ขอเกินนี้ถือว่าแม่แบบทำไม่ได้ (เช่น PWM 100 kHz ได้แค่ 28 kHz)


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


@dataclass
class Design:
    spec: dict          # สเปกหลังเติมค่าที่เดา
    guessed: list       # ช่องที่ระบบเดาให้
    picked: object      # values.Picked
    template: object    # templates.Template
    verified: Verified
    svg: str
    steps: list         # บรรทัดคำนวณที่เล่นตอนออกแบบ


def _model_spec(text):
    """ถามโมเดล คืนสเปก หรือ None ถ้าไม่มีโมเดลหรือคำตอบไม่ใช่รูปแบบงานนี้ (ชื่อวงจรแปลก ช่องเกิน)"""
    from .. import interpret
    from ..llm_format import DESIGN_FIELDS, design_messages, parse_design
    got = parse_design(interpret.ask(design_messages(text), timeout=60))
    if got is None:
        return None
    c = got['circuit']
    if not isinstance(c, str):
        return None
    if c == 'unknown':
        return got
    if c not in DESIGN_FIELDS or set(got) - {'circuit', *DESIGN_FIELDS[c]}:
        return None
    return got


def parse(text):
    """ประโยค → (สเปก, 'model' | 'rules'): ถามโมเดลก่อน ใช้กฎจับคำเมื่อไม่มีโมเดลหรือโมเดลตอบผิดรูปแบบ"""
    from .rules import parse_rules
    spec = _model_spec(text)
    return (spec, 'model') if spec is not None else (parse_rules(text), 'rules')


def build(spec):
    """สเปก → Design หรือข้อความไทยบอกเหตุผลที่ออกแบบไม่ได้"""
    from .spec import check_spec
    from .svg import render_svg
    from .templates import template
    from .values import pick
    checked = check_spec(spec)
    if checked.problem:
        return checked.problem
    s = checked.spec
    picked = pick(s)
    if picked.error is not None and abs(picked.error) > MAX_ERROR:
        return f'แม่แบบนี้ทำได้ใกล้สุด: {picked.text} คลาดเกิน {MAX_ERROR:.0%} จึงไม่ออกแบบให้'
    t = template(s['circuit'], picked, s)
    return Design(s, checked.guessed, picked, t, verify(t, picked, s), render_svg(t, style=False), list(picked.steps))
