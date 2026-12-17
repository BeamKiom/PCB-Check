"""หาวงจรที่รู้จักบนบอร์ด (spec 4.1) และคำนวณค่าตามสูตร datasheet (spec 4.2)
ใช้ตาราง circuits.json ไม่ใช้โมเดล IC ที่ตารางไม่รู้จักให้โมเดลบอกหมวดใน interpret.guess_circuits"""
import json
import math
import re
from dataclasses import dataclass
from pathlib import Path

from .parts import _clean
from .values import nearest_e24, parse_value, volts_from_name

GROUND = re.compile(r'^(GND|AGND|DGND|PGND|SGND|VSS|0V|GNDA|GNDD)\b', re.I)
LED_REF = re.compile(r'^LED\d', re.I)


@dataclass(frozen=True)
class Calc:
    text: str
    value: float | None
    unit: str
    want: float | None = None
    ok: bool | None = None
    fix: str = ''


@dataclass(frozen=True)
class Found:
    ref: str
    value: str
    kind: str
    name: str
    parts: tuple = ()
    calc: Calc | None = None
    note: str = ''
    by: str = 'table'


class CircuitTable:
    def __init__(self, entries, hide_test_only=False):
        self.entries = entries
        self.hide = hide_test_only
        self._re = [(e, re.compile(e['pattern'])) for e in entries]
        self._hidden = tuple(_clean(n) for e in entries for n in e.get('test_only', ()))
        self.led = next(e for e in entries if e['kind'] == 'led')

    @classmethod
    def load(cls, path=Path(__file__).with_name('circuits.json'), hide_test_only=False):
        return cls(json.loads(Path(path).read_text(encoding='utf-8'))['circuits'], hide_test_only)

    def match(self, value):
        text = _clean(value)
        if not text:
            return None
        # 'AMS1117 3.3' ลองแบบต่อด้วยขีดก่อน แล้วค่อยแยกเป็นคำ
        # KiCad มักต่อท้ายชื่อรุ่นด้วยตัวถัง เช่น LM317_TO-220 จึงลองตัดที่ _ ด้วย
        for candidate in dict.fromkeys((text, text.replace(' ', '-'), *text.split(), *re.split(r'[ _]', text))):
            if self.hide and self._hidden and candidate.startswith(self._hidden):
                return None
            for entry, rx in self._re:
                if rx.fullmatch(candidate):
                    return entry
        return None


# ---------- หน่วยและการแสดงค่า ----------
_PREFIX = ((1e6, 'M'), (1e3, 'k'), (1, ''), (1e-3, 'm'), (1e-6, 'µ'), (1e-9, 'n'), (1e-12, 'p'))


def fmt(value, unit):
    if value == 0:
        return f'0 {unit}'
    for scale, p in _PREFIX:
        if abs(value) >= scale * .9995:
            return f'{float(f"{value / scale:.3g}"):g} {p}{unit}'
    return f'{value:.3g} {unit}'


# ---------- ตัวช่วยอ่านวงจรรอบ IC ----------
class _Board:
    def __init__(self, net_pins, roles):
        self.roles = roles
        self.by_ref = {}
        for net, pins in net_pins.items():
            for p in pins:
                self.by_ref.setdefault(p.ref, []).append((p, net))

    def ground(self, net):
        return self.roles.get(net) == 'ground' or bool(GROUND.match(net or ''))

    def two_pin(self, prefix):
        """[(ref, value, {เส้นสองเส้น})] ของอุปกรณ์สองขา เช่น R, C"""
        out = []
        for ref, pins in self.by_ref.items():
            if re.match(rf'^{prefix}\d', ref, re.I):
                nets = {n for _, n in pins}
                if len(nets) == 2:
                    out.append((ref, pins[0][0].value, nets))
        return out

    def between(self, prefix, a, b):
        """อุปกรณ์ที่ขาหนึ่งอยู่บนเส้น a อีกขาอยู่บนเส้น b (b='GND' คือเส้นกราวด์ใดก็ได้)"""
        for ref, value, nets in self.two_pin(prefix):
            if a in nets:
                other = next(iter(nets - {a}))
                if other == b or (b == 'GND' and self.ground(other)):
                    return ref, value, other
        return None

    def others(self, prefix, a, exclude=()):
        """อุปกรณ์บนเส้น a ที่อีกขาไม่ลงกราวด์"""
        return [(ref, value, next(iter(nets - {a}))) for ref, value, nets in self.two_pin(prefix)
                if a in nets and ref not in exclude and not self.ground(next(iter(nets - {a})))]


def _role(entry, pin):
    keys = [k for k in (_clean(pin.func), _clean(pin.number)) if k]
    for key in keys:
        for role, names in entry['pins'].items():
            if key in {_clean(n) for n in names}:
                return role
    return None


def _nets(entry, pins):
    """{หน้าที่ขา: ชื่อเส้น} ดูชื่อขาก่อนเลขขา"""
    out = {}
    for p, net in sorted(pins, key=lambda x: not x[0].func):
        role = _role(entry, p)
        if role and role not in out:
            out[role] = net
    return out


def _read(part, unit):
    """(ค่า, ข้อความ) หรือ (None, เหตุผล)"""
    if part is None:
        return None, None
    ref, value, _ = part
    v = parse_value(value, unit)
    return (v, f'{ref} {fmt(v, "Ω" if unit == "ohm" else "F")}') if v is not None else (None, f'อ่านค่า {ref} ({value or "ว่าง"}) ไม่ได้')


def _compare(value, net, tol, fix_of):
    want = volts_from_name(net)
    if want is None or value is None:
        return {}
    ok = abs(value - want) <= abs(want) * tol
    return {'want': want, 'ok': ok, 'fix': '' if ok else fix_of(want)}


# ---------- สูตรแต่ละแบบ คืน (Calc | None, ref ที่ใช้, note) ----------
def _fixed(entry, b, nets, value, tol):
    text = _clean(value)
    m = re.search(entry['params']['vout'], text) or re.search(entry['params']['vout'], text.replace(' ', '-'))
    if not m or 'out' not in nets:
        return None, (), 'ไม่รู้ขาออกหรือแรงดันของรุ่นนี้'
    v = float(m[1]) * (-1 if entry['params'].get('negative') else 1)
    cmp = _compare(v, nets['out'], tol, lambda w: f'ชื่อเส้น {nets["out"]} บอก {fmt(w, "V")} แต่ {value} ให้ {fmt(v, "V")} ให้เปลี่ยนรุ่นหรือแก้ชื่อเส้น')
    return Calc(f'แรงดันออก {fmt(v, "V")} ({nets["out"]})', v, 'V', **cmp), (), ''


def _divider(entry, b, top, bottom, out, tol, vref):
    (rt, tt), (rb, tb) = _read(top, 'ohm'), _read(bottom, 'ohm')
    if rt is None or rb is None or rb == 0:
        missing = [t for t in (tt, tb) if t and t.startswith('อ่าน')]
        return None, (), missing[0] if missing else 'หาตัวต้านทานแบ่งแรงดันไม่ครบ'
    v = vref * (1 + rt / rb)

    def fix(want):
        need = rb * (want / vref - 1)
        if need <= 0:
            return f'ได้ {fmt(want, "V")} ด้วยตัวต้านทานชุดนี้ไม่ได้'
        return f'ถ้าจะได้ {fmt(want, "V")} เปลี่ยน {top[0]} เป็น ≈ {fmt(need, "Ω")} (ค่ามาตรฐานใกล้สุด {fmt(nearest_e24(need), "Ω")})'
    cmp = _compare(v, out, tol, fix)
    return Calc(f'{tt}, {tb} → แรงดันออก ≈ {fmt(v, "V")} ({out})', v, 'V', **cmp), (top[0], bottom[0]), ''


def _lm317(entry, b, nets, value, tol):
    if not {'out', 'adj'} <= set(nets):
        return None, (), 'ไม่รู้ขา OUT/ADJ'
    top = b.between('R', nets['out'], nets['adj'])
    bottom = b.between('R', nets['adj'], 'GND')
    if not top or not bottom:
        return None, (), 'หาตัวต้านทาน OUT–ADJ และ ADJ–GND ไม่ครบ'
    # LM317: Vout = Vref(1 + R2/R1) โดย R2 คือ ADJ–GND, R1 คือ OUT–ADJ (กลับด้านกับขา FB ของตัวสวิตชิ่ง)
    return _divider(entry, b, bottom, top, nets['out'], tol, entry['params']['vref'])


def _feedback(entry, b, nets, value, tol):
    if 'fb' not in nets:
        return None, (), 'ไม่รู้ขา FB'
    bottom = b.between('R', nets['fb'], 'GND')
    tops = b.others('R', nets['fb'], exclude={bottom[0]} if bottom else ())
    if not bottom or not tops:
        return None, (), 'หาตัวต้านทานแบ่งแรงดันที่ขา FB ไม่ครบ'
    top = tops[0]
    return _divider(entry, b, top, bottom, top[2], tol, entry['params']['vref'])


def _555(entry, b, nets, value, tol):
    if not {'thr', 'trig', 'dis', 'vcc'} <= set(nets):
        return None, (), 'ไม่รู้ขา THR/TRIG/DIS/VCC', entry['name']
    thr, trig, dis, vcc = nets['thr'], nets['trig'], nets['dis'], nets['vcc']
    cap = b.between('C', thr, 'GND')
    c, tc = _read(cap, 'farad')
    if thr == trig and dis != thr:
        ra, rb = b.between('R', vcc, dis), b.between('R', dis, thr)
        (va, ta), (vb, tb) = _read(ra, 'ohm'), _read(rb, 'ohm')
        name = 'วงจรกำเนิดความถี่ 555 (astable)'
        if not (ra and rb and cap):
            return None, (), 'หา Ra (VCC–DIS), Rb (DIS–THR) หรือ C (THR–GND) ไม่ครบ', name
        if None in (va, vb, c):
            return None, (), next(t for t in (ta, tb, tc) if t.startswith('อ่าน')), name
        if not (va + 2 * vb > 0 and c > 0):
            return None, (), 'ค่า R หรือ C เป็นศูนย์ คำนวณความถี่ไม่ได้', name
        f = 1.44 / ((va + 2 * vb) * c)
        duty = (va + vb) / (va + 2 * vb)
        return Calc(f'Ra {ta}, Rb {tb}, C {tc} → ≈ {fmt(f, "Hz")}, duty ≈ {duty:.0%}', f, 'Hz'), (ra[0], rb[0], cap[0]), '', name
    if thr == dis and trig != thr:
        r = b.between('R', vcc, thr)
        v, t = _read(r, 'ohm')
        name = 'วงจรตั้งเวลา 555 (monostable)'
        if not (r and cap):
            return None, (), 'หา R (VCC–THR) หรือ C (THR–GND) ไม่ครบ', name
        if None in (v, c):
            return None, (), next(x for x in (t, tc) if x.startswith('อ่าน')), name
        if not (v > 0 and c > 0):
            return None, (), 'ค่า R หรือ C เป็นศูนย์ คำนวณช่วงเวลาไม่ได้', name
        width = 1.1 * v * c
        return Calc(f'R {t}, C {tc} → ช่วงเวลา ≈ {fmt(width, "s")}', width, 's'), (r[0], cap[0]), '', name
    return None, (), 'ต่อขาแบบที่ไม่ใช่ astable หรือ monostable มาตรฐาน', entry['name']


def _tp4056(entry, b, nets, value, tol):
    r = b.between('R', nets.get('prog'), 'GND') if 'prog' in nets else None
    v, t = _read(r, 'ohm')
    if not r:
        return None, (), 'หา R ที่ขา PROG ไม่พบ'
    if not v:
        return None, (), t
    amps = 1200 / v
    return Calc(f'R_PROG {t} → กระแสชาร์จ ≈ {fmt(amps, "A")}', amps, 'A'), (r[0],), ''


def _led(entry, b, nets, value, tol):
    if not {'a', 'k'} <= set(nets):
        return None, (), 'ไม่รู้ขา A/K'
    if b.ground(nets['a']) and not b.ground(nets['k']):  # footprint นับเลขขากลับด้าน: ขาที่ลงกราวด์คือแคโทด
        nets = {**nets, 'a': nets['k'], 'k': nets['a']}
    vf = entry['params']['vf']
    if b.ground(nets['k']):
        r = b.between('R', nets['a'], None) or next(iter(b.others('R', nets['a'])), None)
        supply = r[2] if r else None
    else:
        r = b.between('R', nets['k'], 'GND')
        supply = nets['a']
    if not r:
        return None, (), 'ไม่มีตัวต้านทานอนุกรม'
    v, t = _read(r, 'ohm')
    volts = volts_from_name(supply)
    if not v:
        return None, (r[0],), t or 'อ่านค่าตัวต้านทานไม่ได้'
    if volts is None:
        return None, (r[0],), f'ไม่รู้แรงดันของเส้น {supply} จากชื่อเส้น'
    amps = max(volts - vf, 0) / v
    return Calc(f'{t} จาก {supply} → กระแส ≈ {fmt(amps, "A")} (คิด LED ตก {vf:g} V)', amps, 'A'), (r[0],), ''


FORMULAS = {'fixed': _fixed, 'lm317': _lm317, 'feedback': _feedback, '555': _555, 'tp4056': _tp4056, 'led': _led}


def find_circuits(net_pins, roles, table, tolerance=.05):
    """net_pins: {ชื่อเส้น: [Pin]} roles: {ชื่อเส้น: power/ground/signal} คืน [Found] เรียงตาม ref"""
    b = _Board(net_pins, roles)
    out = []
    for ref, pins in b.by_ref.items():
        value = pins[0][0].value
        entry = table.match(value) or (table.led if LED_REF.match(ref) else None)
        if not entry:
            continue
        name, calc, used, note = entry['name'], None, (), ''
        formula = FORMULAS.get(entry['formula'])
        if formula:
            got = formula(entry, b, _nets(entry, pins), value, tolerance)
            calc, used, note = got[:3]
            name = got[3] if len(got) > 3 else name
        out.append(Found(ref, value, entry['kind'], name, tuple(used), calc, note))
    return sorted(out, key=lambda f: (re.sub(r'\d+', '', f.ref), int(re.sub(r'\D', '', f.ref) or 0)))


def is_indicator_led(f):
    """LED ดวงจากตาราง (ไม่ใช่ IC ขับ LED ที่โมเดลเดาเป็นหมวด led)"""
    return f.kind == 'led' and f.by == 'table'


def board_line(found):
    if not found:
        return 'ไม่พบวงจรที่รู้จักบนบอร์ดนี้'
    leds = [f for f in found if is_indicator_led(f)]
    items = []
    for f in found:
        if is_indicator_led(f):
            continue
        extra = f' {fmt(f.calc.value, "V")}' if f.calc and f.calc.unit == 'V' else ''
        items.append(f'{f.name}{extra} ({f.ref} {f.value})')
    if leds:
        items.append(f'ไฟแสดงสถานะ LED {len(leds)} ดวง')
    return 'บอร์ดนี้มี: ' + ', '.join(dict.fromkeys(items))
