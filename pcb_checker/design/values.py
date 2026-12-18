"""เลือกค่าอุปกรณ์ที่มีขายจริงให้ได้ใกล้สเปกที่สุด (เอกสารออกแบบข้อ 5 ขั้น 3)"""
import math
from dataclasses import dataclass, field

from ..circuits import fmt
from .spec import COLOR_TH, COLORS

E12 = (1.0, 1.2, 1.5, 1.8, 2.2, 2.7, 3.3, 3.9, 4.7, 5.6, 6.8, 8.2)
E6 = (1.0, 1.5, 2.2, 3.3, 4.7, 6.8)
RES = tuple(round(m * 10 ** d, 6) for d in range(1, 6) for m in E12) + (1e6,)   # 10 Ω – 1 MΩ
CAPS = tuple(m * 10.0 ** d for d in range(-9, -3) for m in E6) + (1e-3,)          # 1 nF – 1000 µF
POTS = (1e3, 5e3, 10e3, 50e3, 100e3, 500e3, 1e6)
WARN = 0.10
LM317_VREF = 1.25


@dataclass
class Picked:
    values: dict            # ref → ค่าที่พิมพ์บนอุปกรณ์
    actual: dict            # ช่องสเปก → ค่าที่ได้จริง
    text: str               # สรุปภาษาไทย
    error: float | None     # คลาดสัมพัทธ์ที่มากที่สุด
    warn: bool
    steps: list = field(default_factory=list)  # บรรทัดสูตรพร้อมตัวเลข สำหรับเล่นขั้นตอนบนเว็บ


def ohms(v):
    """1000 → '1k', 4700 → '4.7k', 820 → '820'"""
    for scale, p in ((1e6, 'M'), (1e3, 'k'), (1, '')):
        if v >= scale:
            return f'{float(f"{v / scale:.3g}"):g}{p}'
    return f'{v:g}'


def farads(v):
    for scale, p in ((1e-6, 'µ'), (1e-9, 'n'), (1e-12, 'p')):
        if v >= scale * .9995:
            return f'{float(f"{v / scale:.3g}"):g}{p}F'
    return f'{v:g}F'


def _rel(got, want):
    return (got - want) / want


def _pct(e):
    return f'{e:+.1%}'.replace('.0%', '%')


def show(v, unit):
    """แบบ fmt แต่ไม่ใช้ m กับ Hz/× (0.1 Hz อ่านง่ายกว่า 100 mHz)"""
    if unit in ('Hz', '×') and v < 1:
        return f'{v:.3g} {unit}'
    return fmt(v, unit)


def _ask(name, want, got, unit, cover=None):
    """cover='low'/'high': ปลายช่วงที่เกินออกไปข้างนอกไม่นับเป็นความคลาด (ยังครอบคลุมที่ขอ)"""
    e = _rel(got, want)
    shown = e
    if cover == 'low':
        e = max(e, 0.0)
    elif cover == 'high':
        e = min(e, 0.0)
    return f'ขอ{name} {show(want, unit)} ได้ {show(got, unit)} ({_pct(shown)})', e


def _led_r(supply, amps, vf):
    need = (supply - vf) / amps
    r = next((x for x in RES if x >= need * .9999), RES[-1])
    p = (supply - vf) ** 2 / r
    watt = next(w for w in (0.25, 0.5, 1, 2, 5) if w >= p)
    return r, (supply - vf) / r, watt


def _done(values, actual, texts, errors, steps):
    error = max(errors, key=abs) if errors else None
    return Picked(values, actual, ' · '.join(texts), error, error is not None and abs(error) > WARN, steps)


def _indicator(values, supply, ref_r, ref_d):
    r, _, _ = _led_r(supply, 0.01, COLORS['red'])
    values[ref_r], values[ref_d] = ohms(r), 'LED_Red'


def _astable(s):
    f, duty = s['freq_hz'], s['duty']
    cands = []
    ras = [1e3] if duty <= 0.5 else [r for r in RES if r >= 1e3]
    for c in CAPS:
        for ra in ras:
            # Rb ที่ทำให้ได้ความถี่พอดี แล้วลองค่า E12 สองตัวรอบ ๆ
            rb_need = (1.44 / (f * c) - ra) / 2
            if rb_need < 1e3 / 2:
                continue
            for rb in _around(rb_need):
                got = 1.44 / ((ra + 2 * rb) * c)
                d = (ra + rb) / (ra + 2 * rb)
                cands.append((abs(_rel(got, f)) + 0.5 * abs(d - duty), ra, rb, c, got, d))
    if not cands:
        return None
    _, ra, rb, c, got, d = _sensible(cands, lambda x: x[2])
    values = {'R1': ohms(ra), 'R2': ohms(rb), 'C1': farads(c), 'C2': '10nF'}
    _indicator(values, s['supply_v'], 'R3', 'D1')
    t, e = _ask('ความถี่', f, got, 'Hz')
    steps = [f'f = 1.44 / ((Ra + 2Rb) × C) = 1.44 / (({ohms(ra)} + 2×{ohms(rb)}) × {farads(c)}) = {show(got, "Hz")}',
             f'duty = (Ra + Rb) / (Ra + 2Rb) = {d:.0%}']
    texts = [t, f'duty {d:.0%}' + (' (แบบมาตรฐานได้เกิน 50% เสมอ)' if duty <= 0.5 else '')]
    return _done(values, {'freq_hz': got, 'duty': d}, texts, [e], steps)


def _sensible(cands, resistor):
    """ในตัวเลือกที่คลาดไม่เกินตัวที่ดีที่สุด + 0.5% เลือกตัวที่ R ใกล้ 47k ที่สุด
    (C ไม่ใหญ่จนต้องใช้ตัวเก็บประจุอิเล็กโทรไลต์ค่าสูงที่คลาดเคลื่อนมาก และ R ไม่ต่ำจนกินกระแส)"""
    best = min(c[0] for c in cands)
    near = [c for c in cands if c[0] <= best + 0.005]
    return min(near, key=lambda c: (abs(math.log(resistor(c) / 47e3)), c[0]))


def _around(x):
    """ค่า E12 สองตัวที่ใกล้ x ที่สุด (ล่างและบน)"""
    lower = [r for r in RES if r <= x]
    upper = [r for r in RES if r >= x]
    return {v for v in (lower[-1] if lower else None, upper[0] if upper else None) if v}


def _monostable(s):
    t = s['time_s']
    cands = [(abs(_rel(1.1 * r * c, t)), r, c, 1.1 * r * c)
             for c in CAPS for r in _around(t / (1.1 * c)) if 1e3 <= r <= 1e6]
    if not cands:
        return None
    _, r, c, got = _sensible(cands, lambda x: x[1])
    values = {'R1': ohms(r), 'C1': farads(c), 'C2': '10nF', 'R2': '10k'}
    _indicator(values, s['supply_v'], 'R3', 'D1')
    text, e = _ask('เวลา', t, got, 's')
    return _done(values, {'time_s': got}, [text], [e], [f't = 1.1 × R × C = 1.1 × {ohms(r)} × {farads(c)} = {fmt(got, "s")}'])


IRF740_RDS_ON = 0.55   # Ω ที่ Vgs 10 V (datasheet)
NE555_DROP = 1.7       # V ขาออก 555 ต่ำกว่าไฟเลี้ยงประมาณนี้


def _heat_note(part, watts):
    """ข้อควรระวังที่ตัวคำนวณเดิมไม่ได้ตรวจ: เกิน 1 W ตัวถัง TO-220 เปล่าร้อนเกินจับ (รีวิว 18 ธ.ค.)"""
    return [f'{part} ร้อน ≈ {watts:.1f} W ต้องติดฮีทซิงก์'] if watts > 1 else []


def _pwm_notes(supply, load):
    notes = _heat_note('IRF740', load ** 2 * IRF740_RDS_ON)
    if supply < 10:
        notes.insert(0, f'ระวัง: ไฟ {supply:g} V ทำให้แรงดันเกต IRF740 เหลือ ≈ {supply - NE555_DROP:.1f} V ต่ำเกินจะเปิดเต็มที่ '
                        f'(ใช้ไฟ ≥ 10 V หรือเปลี่ยนเป็น MOSFET logic-level เช่น IRLZ44N)')
    return notes


def _pwm(s):
    f, rv = s['freq_hz'], 50e3
    best = None
    for c in CAPS:
        for ra in (r for r in RES if 1e3 <= r <= 10e3):
            got = 1.44 / ((ra + rv) * c)
            key = abs(_rel(got, f))
            if best is None or key < best[0]:
                best = key, ra, c, got
    _, ra, c, got = best
    low = ra / (ra + rv)
    values = {'R1': ohms(ra), 'RV1': ohms(rv), 'D1': '1N4148', 'D2': '1N4148', 'C1': farads(c), 'C2': '10nF',
              'R2': '100', 'R3': '10k', 'Q1': 'IRF740', 'D3': '1N5822'}
    text, e = _ask('ความถี่', f, got, 'Hz')
    notes = _pwm_notes(s['supply_v'], s['load_a'])
    steps = [f'f = 1.44 / ((Ra + RV) × C) = 1.44 / (({ohms(ra)} + {ohms(rv)}) × {farads(c)}) = {show(got, "Hz")}',
             f'duty = Ra / (Ra + RV) ถึง 100% = {low:.0%}–100%']
    return _done(values, {'freq_hz': got, 'duty_min': low}, [text, f'ปรับ duty ได้ ≈ {low:.0%}–100%', *notes], [e], steps)


def _lm317(s):
    v = lambda r1, r2: LM317_VREF * (1 + r2 / r1)
    values = {'C1': '100nF', 'C2': '1µF'}
    if s['vout_v'] is not None:
        want, r1 = s['vout_v'], 240
        r2 = min(RES, key=lambda r: abs(math.log(r / (r1 * (want / LM317_VREF - 1))))) if want > LM317_VREF else None
        got = v(r1, r2) if r2 else LM317_VREF
        values.update({'R1': '240', **({'R2': ohms(r2)} if r2 else {})})
        text, e = _ask('แรงดันออก', want, got, 'V')
        step = f'Vout = 1.25 × (1 + R2 / R1) = 1.25 × (1 + {ohms(r2)} / 240) = {fmt(got, "V")}' if r2 else 'Vout = 1.25 V'
        return _done(values, {'vout_v': got}, [text, *_heat_note('LM317', (s['vin_v'] - want) * s['load_a'])], [e], [step])
    lo, hi = s['vout_min_v'], s['vout_max_v']
    best = None
    # R1 ไม่เกิน 360 Ω ให้มีกระแสผ่านอย่างน้อย ~3.5 mA ตาม datasheet; เสมอกันเลือก 240 Ω
    for r1 in (r for r in RES if 100 <= r <= 360):
        for r2 in (0, *RES):
            vmin = v(r1, r2)
            if vmin > lo * 1.0001:
                break
            for pot in POTS:
                vmax = v(r1, r2 + pot)
                if vmax < hi:
                    continue
                key = (abs(_rel(vmin, lo)) + _rel(vmax, hi), r1 != 240)
                if best is None or key < best[0]:
                    best = key, r1, r2, pot, vmin, vmax
    _, r1, r2, pot, vmin, vmax = best
    values.update({'R1': ohms(r1), 'RV1': ohms(pot), **({'R2': ohms(r2)} if r2 else {})})
    t1, e1 = _ask('ต่ำสุด', lo, vmin, 'V', 'low')
    t2, e2 = _ask('สูงสุด', hi, vmax, 'V', 'high')
    adj = f'{ohms(r2)} + RV' if r2 else 'RV'
    steps = [f'Vout = 1.25 × (1 + ({adj}) / R1) โดย R1 = {ohms(r1)}, RV = 0–{ohms(pot)}',
             f'= {fmt(vmin, "V")} ถึง {fmt(vmax, "V")}']
    heat = _heat_note('LM317', (s['vin_v'] - lo) * s['load_a'])  # ร้อนสุดตอนหมุนไปแรงดันต่ำสุด
    return _done(values, {'vout_min_v': vmin, 'vout_max_v': vmax}, [t1, t2, *heat], [e1, e2], steps)


def _opamp(s):
    values = {'C1': '100nF'}
    if s['gain'] is not None:
        want = s['gain']
        if want == 1:
            return _done(values, {'gain': 1}, ['บัฟเฟอร์ ขยาย 1 เท่า (ต่อขาออกเข้าขาลบตรง ๆ)'], [0.0],
                         ['gain = 1 (บัฟเฟอร์ ไม่ต้องใช้ตัวต้านทาน)'])
        rg = 10e3 if (want - 1) * 10e3 <= 1e6 else 1e3
        rf = min(RES, key=lambda r: abs(math.log(r / ((want - 1) * rg))))
        got = 1 + rf / rg
        values.update({'R1': ohms(rg), 'R2': ohms(rf)})
        text, e = _ask('อัตราขยาย', want, got, '×')
        return _done(values, {'gain': got}, [text.replace(' ×', ' เท่า')], [e],
                     [f'gain = 1 + Rf / Rg = 1 + {ohms(rf)} / {ohms(rg)} = {got:.3g} เท่า'])
    lo, hi = s['gain_min'], s['gain_max']
    best = None
    for rg in (10e3, 1e3):
        fixed = [0.0] if lo == 1 else sorted(_around((lo - 1) * rg))
        for rf in fixed:
            for pot in POTS:
                gmin, gmax = 1 + rf / rg, 1 + (rf + pot) / rg
                if gmax < hi * .9999 or gmin > lo * 1.0001 and rf:
                    continue
                key = abs(_rel(gmin, lo)) + abs(_rel(gmax, hi))
                if best is None or key < best[0] - 1e-9:
                    best = key, rg, rf, pot, gmin, gmax
    _, rg, rf, pot, gmin, gmax = best
    values.update({'R1': ohms(rg), 'RV1': ohms(pot), **({'R2': ohms(rf)} if rf else {})})
    t1, e1 = _ask('ต่ำสุด', lo, gmin, '×', 'low')
    t2, e2 = _ask('สูงสุด', hi, gmax, '×', 'high')
    top = f'{ohms(rf)} + RV' if rf else 'RV'
    steps = [f'gain = 1 + ({top}) / Rg โดย Rg = {ohms(rg)}, RV = 0–{ohms(pot)}', f'= {gmin:.3g} ถึง {gmax:.3g} เท่า']
    return _done(values, {'gain_min': gmin, 'gain_max': gmax},
                 [x.replace(' ×', ' เท่า') for x in (t1, t2)], [e1, e2], steps)


def _led(s):
    vf = COLORS[s['color']]
    r, amps, watt = _led_r(s['supply_v'], s['led_a'], vf)
    values = {'R1': ohms(r), 'D1': f'LED_{s["color"].capitalize()}'}
    text, e = _ask('กระแส', s['led_a'], amps, 'A')
    w = {0.25: '1/4', 0.5: '1/2'}.get(watt, f'{watt:g}')
    steps = [f'R = (Vs − Vf) / I = ({s["supply_v"]:g} − {vf:g}) / {fmt(s["led_a"], "A")} → ใช้ {ohms(r)} Ω',
             f'I = ({s["supply_v"]:g} − {vf:g}) / {ohms(r)} = {fmt(amps, "A")}']
    return _done(values, {'led_a': amps}, [text, f'LED สี{COLOR_TH[s["color"]]} ตก {vf:g} V, R1 ทน ≥ {w} W'], [e], steps)


# ---------- แบบอื่นของแต่ละวงจร (เอกสารออกแบบ 2026-12-18) ----------

FIXED_MIN = 1e3   # ตัวต้านทานคงที่อนุกรมกับตัวปรับค่า: หมุนสุดแล้วกระแสเข้าขา DIS ของ 555 ไม่เกิน ~16 mA ที่ 16 V


def _spread(x, value):
    """หา (ต่ำสุด, สูงสุด, R คงที่, RV, C) ที่ปรับได้ราวครึ่งเท่าถึงสองเท่าของ x  value(r, c) เพิ่มตาม r"""
    best = None
    for c in CAPS:
        for pot in POTS:
            for r in RES:
                if r < FIXED_MIN:
                    continue
                lo, hi = value(r, c), value(r + pot, c)
                if lo > x / 1.4:
                    break
                if hi < x * 1.4:
                    continue
                key = abs(math.log(2 * lo / x)) + abs(math.log(hi / (2 * x))) + .05 * abs(math.log(pot / 100e3))
                if best is None or key < best[0]:
                    best = key, lo, hi, r, pot, c
    return best and best[1:]


def _cover(name, want, lo, hi, unit):
    return f'ขอ{name} {show(want, unit)} หมุนปรับได้ {show(lo, unit)} – {show(hi, unit)}'


def _astable_alt(s):
    p = _astable(s)
    if p:
        _indicator(p.values, s['supply_v'], 'R4', 'D2')
    return p


def _astable_speed(s):
    if s['duty'] > .5:   # ปรับ Rb แล้ว duty เปลี่ยนตาม ขอ duty เจาะจงไม่ได้
        return None
    ra = 1e3
    got = _spread(1 / s['freq_hz'], lambda rb, c: (ra + 2 * rb) * c / 1.44)
    if not got:
        return None
    lo, hi, r, pot, c = 1 / got[1], 1 / got[0], *got[2:]
    values = {'R1': ohms(ra), 'R2': ohms(r), 'RV1': ohms(pot), 'C1': farads(c), 'C2': '10nF'}
    _indicator(values, s['supply_v'], 'R3', 'D1')
    steps = [f'f = 1.44 / ((Ra + 2Rb) × C) โดย Ra = {ohms(ra)}, Rb = {ohms(r)} + RV (0–{ohms(pot)}), C = {farads(c)}',
             f'= {show(lo, "Hz")} ถึง {show(hi, "Hz")}']
    return _done(values, {'freq_min_hz': lo, 'freq_max_hz': hi}, [_cover('ความถี่', s['freq_hz'], lo, hi, 'Hz')], [0.0], steps)


def _monostable_adj(s):
    got = _spread(s['time_s'], lambda r, c: 1.1 * r * c)
    if not got:
        return None
    lo, hi, r, pot, c = got
    values = {'R1': ohms(r), 'RV1': ohms(pot), 'C1': farads(c), 'C2': '10nF', 'R2': '10k'}
    _indicator(values, s['supply_v'], 'R3', 'D1')
    steps = [f't = 1.1 × R × C โดย R = {ohms(r)} + RV (0–{ohms(pot)}), C = {farads(c)}', f'= {fmt(lo, "s")} ถึง {fmt(hi, "s")}']
    return _done(values, {'time_min_s': lo, 'time_max_s': hi}, [_cover('เวลา', s['time_s'], lo, hi, 's')], [0.0], steps)


def _pwm_strip(s):
    p = _pwm(s)
    p.values.pop('D3')   # ไฟ LED ไม่มีแรงดันย้อนแบบมอเตอร์ ไม่ต้องมีไดโอดคร่อมโหลด
    p.text += f' · ใช้ไฟ LED เส้นรุ่น {s["supply_v"]:g} V ให้ตรงกับไฟเลี้ยง'
    return p


def _lm317_protect(s):
    p = _lm317(s)
    p.values.update({'C3': '10µF', 'D1': '1N4007', 'D2': '1N4007'})
    p.steps.append('D1 กันไฟย้อนจากขาออก D2 = ทางคายประจุของ C3 ตอนขาออกลัดวงจร (ตาม datasheet LM317)')
    return p


LM78 = (5, 6, 8, 9, 12, 15, 18, 24)
DROP_78 = 2.5          # V ที่ LM78xx ต้องเหลือไว้ (datasheet ทั่วไป 2 V)
SECONDARY = (6, 9, 12, 15, 18)   # V rms หม้อแปลงที่หาซื้อได้ (24 V ทำให้ไฟเกิน 35 V ตอนไม่มีโหลด)


def _fits_78(s):
    v = s['vout_v']
    return v in LM78 and s['load_a'] <= 1


def _fixed_text(v):
    return f'ขอแรงดันออก {v:g} V ได้ {v:g} V'


def _lm78(s):
    if not _fits_78(s) or s['vin_v'] > (40 if s['vout_v'] == 24 else 35):
        return None
    v = s['vout_v']
    name = f'LM78{int(v):02d}'
    return _done({'C1': '330nF', 'C2': '100nF', 'U1': name}, {'vout_v': v},
                 [_fixed_text(v), *_heat_note(name, (s['vin_v'] - v) * s['load_a'])], [0.0],
                 [f'Vout = {v:g} V คงที่ตามรุ่น {name}', f'Vin {s["vin_v"]:g} V ≥ Vout + {DROP_78} = {v + DROP_78:g} V'])


def _ac78(s):
    """หม้อแปลง 50 Hz → บริดจ์ → C กรอง → LM78xx  เผื่อไฟบ้านตก 10% และขึ้น 10%"""
    if not _fits_78(s):
        return None
    v, load = s['vout_v'], s['load_a']
    bulk = next((c for c in (1000e-6, 2200e-6, 4700e-6, 10000e-6) if load / (100 * c) <= 1.5), None)
    if bulk is None:
        return None
    ripple = load / (100 * bulk)
    low = lambda ac: .9 * ac * math.sqrt(2) - 2 - ripple      # บริดจ์ตก 2 ไดโอด ≈ 2 V
    ac = next((a for a in SECONDARY if low(a) >= v + DROP_78), None)
    high = ac and 1.1 * ac * math.sqrt(2)
    if ac is None or high > 35:
        return None
    name = f'LM78{int(v):02d}'
    rating = next(r for r in (16, 25, 35, 50) if r >= 1.15 * high)
    nominal = ac * math.sqrt(2) - 2 - ripple / 2
    return _done({'C1': f'{bulk * 1e6:g}µF', 'C2': '100nF', 'C3': '330nF', 'U1': name, 'BR1': 'KBU6A'},
                 {'vout_v': v, 'vac': ac, 'vdc_min_v': low(ac), 'vdc_max_v': high},
                 [_fixed_text(v), f'ใช้หม้อแปลงขาออก {ac} V AC', f'C1 ทนแรงดัน ≥ {rating} V', *_heat_note(name, (nominal - v) * load)], [0.0],
                 [f'ไฟหลังบริดจ์ต่ำสุด = 0.9 × {ac} × √2 − 2 − {ripple:.2g} = {low(ac):.1f} V ≥ Vout + {DROP_78} = {v + DROP_78:g} V',
                  f'ระลอก = I / (2 × 50 Hz × C1) = {fmt(load, "A")} / (100 × {bulk * 1e6:g}µF) = {ripple:.2g} V'])


def _opamp_buffer(s):
    if s['gain'] == 1:
        return None
    p = _opamp(s)
    p.steps.append('ชุด B ของ LM358 เป็นบัฟเฟอร์ ขยาย 1 เท่า อัตราขยายรวมจึงเท่าเดิม')
    return p


def _led_triple(s):
    p = _led(s)
    for k in (2, 3):
        p.values.update({f'R{k}': p.values['R1'], f'D{k}': p.values['D1']})
    p.text += f' · กระแสต่อดวง รวม 3 ดวง {fmt(3 * p.actual["led_a"], "A")}'
    return p


PICKERS = {'555_astable': {'std': _astable, 'alt': _astable_alt, 'speed': _astable_speed},
           '555_monostable': {'std': _monostable, 'button': _monostable, 'button_adj': _monostable_adj},
           '555_pwm': {'std': _pwm, 'strip': _pwm_strip},
           'lm317': {'std': _lm317, 'protect': _lm317_protect, '78xx': _lm78, 'ac78xx': _ac78},
           'opamp_noninv': {'std': _opamp, 'buffer': _opamp_buffer},
           'led': {'std': _led, 'triple': _led_triple, 'button': _led}}


def pick(spec, variant='std'):
    """spec ที่ผ่าน check_spec แล้ว คืน None ถ้าแบบนี้ทำตามสเปกไม่ได้"""
    return PICKERS[spec['circuit']][variant](spec)
