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
POT_REF = re.compile(r'^(RV|VR|POT|P)\d', re.I)
DIODE_REF = re.compile(r'^D\d', re.I)
UNCONNECTED = re.compile(r'^unconnected[-_(]', re.I)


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

    def pins_of(self, ref):
        return self.by_ref.get(ref, [])

    def _elements(self):
        """ตัวต้านทานระหว่างสองเส้น: [(refs, ต่ำสุด, สูงสุด, ข้อความ, เส้น a, เส้น b)] ทั้ง R และ RV ที่ต่อแบบปรับค่า"""
        out = []
        for ref, value, nets in self.two_pin('R'):
            v, t = _read((ref, value, None), 'ohm')
            if v is not None:
                a, b = sorted(nets)
                out.append(((ref,), v, v, t, a, b))
        for ref, pins in self.by_ref.items():
            if not POT_REF.match(ref):
                continue
            v, _ = _read((ref, pins[0][0].value, None), 'ohm')
            ends = {p.number: n for p, n in pins if p.number in ('1', '3')}
            wiper = next((n for p, n in pins if p.number == '2'), None)
            if v is None or wiper is None:
                continue
            used = {k: n for k, n in ends.items() if not UNCONNECTED.match(n)}
            if len(used) == 1:  # ต่อแบบปรับค่า (rheostat): แกนกลางกับปลายข้างเดียว
                a, b = sorted((wiper, *used.values()))
                out.append(((ref,), 0.0, v, f'{ref} 0–{fmt(v, "Ω")}', a, b))
            elif len(used) == 2 and len(set(used.values())) == 2:
                e1, e3 = used['1'], used['3']
                if wiper in (e1, e3):  # ปลายข้างหนึ่งต่อกับแกนกลาง = ปรับค่าเหมือนกัน
                    a, b = sorted((e1, e3))
                    out.append(((ref,), 0.0, v, f'{ref} 0–{fmt(v, "Ω")}', a, b))
        return out

    def resist(self, a, b):
        """ความต้านทานจากเส้น a ไปเส้น b ต่ออนุกรมได้ไม่เกิน 2 ตัว ผ่านเส้นกลางที่มีแค่สองขา
        คืน (ต่ำสุด, สูงสุด, ข้อความ, (ref...)) หรือ None   b='GND' คือกราวด์ใดก็ได้"""
        hit = lambda n: n == b or (b == 'GND' and self.ground(n))
        elements = self._elements()
        for refs, lo, hi, text, x, y in elements:
            if a in (x, y) and hit(y if x == a else x):
                return lo, hi, text, refs
        count = {}
        for refs, *_, x, y in elements:
            for n in (x, y):
                count[n] = count.get(n, 0) + 1
        for r1, lo1, hi1, t1, x1, y1 in elements:
            if a not in (x1, y1):
                continue
            mid = y1 if x1 == a else x1
            if len(self.pins_on(mid)) != 2:
                continue
            for r2, lo2, hi2, t2, x2, y2 in elements:
                if r2 != r1 and mid in (x2, y2) and hit(y2 if x2 == mid else x2):
                    return lo1 + lo2, hi1 + hi2, f'{t1} + {t2}', r1 + r2
        return None

    def pins_on(self, net):
        return [p for pins in self.by_ref.values() for p, n in pins if n == net]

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
    if v is None:  # ค่าแบบ KiCad เช่น 'R 50K', 'R Trim 5k', 'C103 (0.01 uF)'
        for piece in [*re.findall(r'\(([^)]*)\)', value or ''), *reversed((value or '').split())]:
            v = parse_value(piece, unit)
            if v is not None:
                break
        code = re.fullmatch(r'C?(\d)(\d)(\d)', (value or '').split()[0]) if unit == 'farad' and v is None and value else None
        if code:
            v = (int(code[1]) * 10 + int(code[2])) * 10 ** int(code[3]) * 1e-12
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
    if top and bottom:
        # LM317: Vout = Vref(1 + R2/R1) โดย R2 คือ ADJ–GND, R1 คือ OUT–ADJ (กลับด้านกับขา FB ของตัวสวิตชิ่ง)
        return _divider(entry, b, bottom, top, nets['out'], tol, entry['params']['vref'])
    top, bottom = b.resist(nets['out'], nets['adj']), b.resist(nets['adj'], 'GND')
    if not top or not bottom or top[0] <= 0:
        return None, (), 'หาตัวต้านทาน OUT–ADJ และ ADJ–GND ไม่ครบ'
    vref = entry['params']['vref']
    lo, hi = vref * (1 + bottom[0] / top[1]), vref * (1 + bottom[1] / top[0])
    text = f'{top[2]} (OUT–ADJ), {bottom[2]} (ADJ–GND) → แรงดันออกปรับได้ ≈ {_span(lo, hi, "V")} ({nets["out"]})'
    return Calc(text, None, 'V'), (*top[3], *bottom[3]), ''


def _feedback(entry, b, nets, value, tol):
    if 'fb' not in nets:
        return None, (), 'ไม่รู้ขา FB'
    bottom = b.between('R', nets['fb'], 'GND')
    tops = b.others('R', nets['fb'], exclude={bottom[0]} if bottom else ())
    if not bottom or not tops:
        return None, (), 'หาตัวต้านทานแบ่งแรงดันที่ขา FB ไม่ครบ'
    top = tops[0]
    return _divider(entry, b, top, bottom, top[2], tol, entry['params']['vref'])


def _span(lo, hi, unit):
    return fmt(lo, unit) if math.isclose(lo, hi, rel_tol=1e-6) else f'{fmt(lo, unit)} – {fmt(hi, unit)}'


def _555(entry, b, nets, value, tol):
    if not {'thr', 'trig', 'dis', 'vcc'} <= set(nets):
        return None, (), 'ไม่รู้ขา THR/TRIG/DIS/VCC', entry['name']
    thr, trig, dis, vcc = nets['thr'], nets['trig'], nets['dis'], nets['vcc']
    cap = b.between('C', thr, 'GND')
    c, tc = _read(cap, 'farad')
    if thr == trig and dis != thr:
        ra, rb = b.resist(vcc, dis), b.resist(dis, thr)
        name = 'วงจรกำเนิดความถี่ 555 (astable)'
        if ra and not rb and cap:
            pwm = _pwm(b, dis, thr)
            if pwm:
                return _555_pwm(ra, pwm, c, tc, cap)
        if not (ra and rb and cap):
            return None, (), 'หา Ra (VCC–DIS), Rb (DIS–THR) หรือ C (THR–GND) ไม่ครบ', name
        if c is None:
            return None, (), tc, name
        if not (ra[1] + 2 * rb[1] > 0 and c > 0):
            return None, (), 'ค่า R หรือ C เป็นศูนย์ คำนวณความถี่ไม่ได้', name
        freq = lambda va, vb: 1.44 / ((va + 2 * vb) * c) if va + 2 * vb > 0 else math.inf
        duty = lambda va, vb: (va + vb) / (va + 2 * vb) if va + 2 * vb > 0 else 1
        f_lo, f_hi = freq(ra[1], rb[1]), freq(ra[0], rb[0])
        used = (*ra[3], *rb[3], cap[0])
        if math.isclose(f_lo, f_hi, rel_tol=1e-6):
            text = f'Ra {ra[2]}, Rb {rb[2]}, C {tc} → ≈ {fmt(f_lo, "Hz")}, duty ≈ {duty(ra[0], rb[0]):.0%}'
            return Calc(text, f_lo, 'Hz'), used, '', name
        if math.isinf(f_hi):
            return None, used, 'ตัวต้านทานปรับค่าหมุนสุดแล้วเหลือ 0 Ω คำนวณความถี่สูงสุดไม่ได้', name
        text = f'Ra {ra[2]}, Rb {rb[2]}, C {tc} → ปรับได้ ≈ {_span(f_lo, f_hi, "Hz")}'
        return Calc(text, None, 'Hz'), used, '', name
    if thr == dis and trig != thr:
        r = b.resist(vcc, thr)
        name = 'วงจรตั้งเวลา 555 (monostable)'
        if not (r and cap):
            return None, (), 'หา R (VCC–THR) หรือ C (THR–GND) ไม่ครบ', name
        if c is None:
            return None, (), tc, name
        if not (r[0] > 0 and c > 0):
            return None, (), 'ค่า R หรือ C เป็นศูนย์ คำนวณช่วงเวลาไม่ได้', name
        lo, hi = 1.1 * r[0] * c, 1.1 * r[1] * c
        width = lo if math.isclose(lo, hi, rel_tol=1e-6) else None
        return Calc(f'R {r[2]}, C {tc} → ช่วงเวลา ≈ {_span(lo, hi, "s")}', width, 's'), (*r[3], cap[0]), '', name
    return None, (), 'ต่อขาแบบที่ไม่ใช่ astable หรือ monostable มาตรฐาน', entry['name']


def _pwm(b, dis, thr):
    """555 แบบ PWM: ไดโอดสองตัวจากขา DIS (ตัวหนึ่งหันออก ตัวหนึ่งหันเข้า) ไปปลายสองข้างของตัวต้านทานปรับค่า
    ที่แกนกลางต่อขา THR คืน (ref ไดโอด, ref RV, ค่า RV) หรือ None"""
    out_to, in_from = {}, {}
    for ref, pins in b.by_ref.items():
        if not DIODE_REF.match(ref) or len(pins) != 2:
            continue
        side = {_diode_end(p): n for p, n in pins}
        if side.get('a') == dis and side.get('k'):
            out_to[side['k']] = ref
        elif side.get('k') == dis and side.get('a'):
            in_from[side['a']] = ref
    for ref, pins in b.by_ref.items():
        if not POT_REF.match(ref):
            continue
        at = {p.number: n for p, n in pins}
        if at.get('2') != thr:
            continue
        for x, y in ((at.get('1'), at.get('3')), (at.get('3'), at.get('1'))):
            if x in out_to and y in in_from:
                v, _ = _read((ref, pins[0][0].value, None), 'ohm')
                if v:
                    return (out_to[x], in_from[y]), ref, v
    return None


def _diode_end(pin):
    func = _clean(pin.func)
    if func in ('A', 'ANODE', '+'):
        return 'a'
    if func in ('K', 'CATHODE', 'C', '-'):
        return 'k'
    return {'1': 'k', '2': 'a'}.get(pin.number)  # footprint ไดโอดทั่วไป: ขา 1 แคโทด


def _555_pwm(ra, pwm, c, tc, cap):
    diodes, pot, rv = pwm
    name = 'วงจร PWM 555 (ปรับ duty ด้วยไดโอดและตัวต้านทานปรับค่า)'
    if c is None:
        return None, (), tc, name
    # ชาร์จผ่าน Ra + ส่วนหนึ่งของ RV คายผ่านส่วนที่เหลือ รวมหนึ่งรอบคงที่ (ไม่คิดแรงดันตกที่ไดโอด)
    f = 1.44 / ((ra[0] + rv) * c)
    low, high = ra[0] / (ra[0] + rv), 1.0
    text = (f'Ra {ra[2]}, {pot} {fmt(rv, "Ω")} ผ่าน {diodes[0]}/{diodes[1]}, C {tc} → ≈ {fmt(f, "Hz")} '
            f'ปรับ duty ได้ ≈ {low:.0%}–{high:.0%} (ยังไม่คิดแรงดันตกที่ไดโอด)')
    return Calc(text, f, 'Hz'), (*ra[3], *diodes, pot, cap[0]), '', name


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


# ---------- ออปแอมป์ (ไม่อยู่ใน circuits.json เพื่อไม่ให้ข้อมูลเทรนงาน circuit เปลี่ยน) ----------
OPAMP = re.compile(r'(LM358|LM2904|LM324|LM2902|TL07[124]|TL08[124]|NE553[24]|LM741|UA741|MCP600[1-4]|LM833|J?RC4558|OPA2134)[A-Z0-9]*')
SINGLE = re.compile(r'LM741|UA741|NE5534|MCP6001')
QUAD = re.compile(r'LM324|LM2902|TL074|TL084|MCP6004')
UNITS = {'single': (('6', '2', '3'),), 'dual': (('1', '2', '3'), ('7', '6', '5')),
         'quad': (('1', '2', '3'), ('7', '6', '5'), ('8', '9', '10'), ('14', '13', '12'))}


def _opamp_family(value):
    text = _clean(value)
    for candidate in dict.fromkeys((text, *re.split(r'[ _]', text))):
        if OPAMP.fullmatch(candidate):
            return 'single' if SINGLE.match(candidate) else 'quad' if QUAD.match(candidate) else 'dual'
    return None


def _gain(lo, hi):
    g = lambda x: f'{x:.3g}'
    return f'{g(lo)} เท่า' if math.isclose(lo, hi, rel_tol=1e-6) else f'{g(lo)}–{g(hi)} เท่า'


def _opamp(b, ref, pins, package):
    """แต่ละชุดในตัว: บัฟเฟอร์ / ขยายไม่กลับเฟส / ขยายกลับเฟส / ไม่มีป้อนกลับ (เปรียบเทียบ)"""
    at = {p.number: n for p, n in pins}
    lines, used, gains, compare = [], [], [], 0
    for i, (o, inv, non) in enumerate(UNITS[package]):
        out, minus, plus = at.get(o), at.get(inv), at.get(non)
        if not out or not minus or UNCONNECTED.match(out) or UNCONNECTED.match(minus):
            continue
        tag = f'ชุด {"ABCD"[i]}: ' if package != 'single' else ''
        if out == minus:
            lines.append(f'{tag}บัฟเฟอร์ (ขยาย 1 เท่า)')
            gains.append((1, 1))
            continue
        rf = b.resist(out, minus)
        if not rf:
            lines.append(f'{tag}ไม่มีป้อนกลับ ทำงานเป็นตัวเปรียบเทียบแรงดัน (comparator)')
            compare += 1
            continue
        rg = b.resist(minus, 'GND')
        if rg and rg[1] > 0 and not b.ground(plus or ''):
            lo, hi = 1 + rf[0] / rg[1], 1 + rf[1] / max(rg[0], 1e-12)
            lines.append(f'{tag}ขยายแบบไม่กลับเฟส: 1 + {rf[2]} / {rg[2]} → ≈ {_gain(lo, hi)}')
            used += [*rf[3], *rg[3]]
            gains.append((lo, hi))
            continue
        rin = next((r for r in b._elements() if minus in r[4:] and set(r[0]).isdisjoint(rf[3])), None)
        if rin and rin[2] > 0:
            lo, hi = rf[0] / rin[2], rf[1] / max(rin[1], 1e-12)
            lines.append(f'{tag}ขยายแบบกลับเฟส: {rf[2]} / {rin[3]} → ≈ −{_gain(lo, hi)}')
            used += [*rf[3], *rin[0]]
            gains.append((-hi, -lo))
            continue
        lines.append(f'{tag}มีป้อนกลับ ({rf[2]}) แต่ไม่ใช่แบบขยายมาตรฐาน คำนวณอัตราขยายไม่ได้')
    if not lines:
        return None
    name = 'วงจรเปรียบเทียบแรงดัน (ออปแอมป์)' if compare == len(lines) else 'วงจรขยายสัญญาณ (ออปแอมป์)'
    value = gains[0][0] if len(gains) == 1 and gains[0][0] == gains[0][1] and len(lines) == 1 else None
    return Found(ref, pins[0][0].value, 'opamp', name, tuple(dict.fromkeys(used)), Calc(' · '.join(lines), value, '×'))


FORMULAS = {'fixed': _fixed, 'lm317': _lm317, 'feedback': _feedback, '555': _555, 'tp4056': _tp4056, 'led': _led}


def find_circuits(net_pins, roles, table, tolerance=.05):
    """net_pins: {ชื่อเส้น: [Pin]} roles: {ชื่อเส้น: power/ground/signal} คืน [Found] เรียงตาม ref"""
    b = _Board(net_pins, roles)
    out = []
    for ref, pins in b.by_ref.items():
        value = pins[0][0].value
        entry = table.match(value) or (table.led if LED_REF.match(ref) else None)
        if not entry:
            package = _opamp_family(value)
            got = _opamp(b, ref, pins, package) if package else None
            if got:
                out.append(got)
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
        extra = f' {fmt(f.calc.value, "V")}' if f.calc and f.calc.unit == 'V' and f.calc.value is not None else ''
        items.append(f'{f.name}{extra} ({f.ref} {f.value})')
    if leds:
        items.append(f'ไฟแสดงสถานะ LED {len(leds)} ดวง')
    return 'บอร์ดนี้มี: ' + ', '.join(dict.fromkeys(items))
