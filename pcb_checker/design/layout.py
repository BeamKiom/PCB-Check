"""จัดผัง: ย้ายและกลับด้านก้อนของวงจร (ไฟเข้า ตัวหลัก ขาออก ฯลฯ) โดยการต่อวงจรไม่เปลี่ยน
ผัง 0 = รูปที่วาดด้วยมือ ผังอื่น ๆ วางก้อนเป็นแถวตามตารางข้างล่าง ก้อนต่อกันด้วยป้ายชื่อเส้นหรือสัญลักษณ์ไฟเลี้ยง"""
import math

from .symbols import load

LAYOUTS = 3
G = 2.54
GAP = 2 * G
# อุปกรณ์สองขาที่สมมาตร: กลับซ้ายขวาแล้วแทนด้วยการหมุนอย่างเดียวได้ (ไม่ต้องใช้กลับด้านพร้อมหมุนในไฟล์ KiCad)
UPRIGHT = ('Device:R_US', 'Device:C', 'Device:C_Polarized')   # ขาอยู่บน/ล่าง
FLAT = ('Device:LED', 'Diode:', 'Switch:')                    # ขาอยู่ซ้าย/ขวา

# แถวบนลงล่าง ในแถวเรียงซ้ายไปขวา tuple = ซ้อนกันในช่องเดียว  ~ = กลับซ้ายขวา  ก้อนที่วงจรนั้นไม่มีจะถูกข้าม
ROWS = {
    '555_astable': ([['out', 'core~', 'in~']], [['core'], ['in', 'out']]),
    '555_monostable': ([['out', 'core~', ('trig~', 'in~')]], [['in', 'trig', 'out'], ['core']]),
    '555_pwm': ([['out', 'core~', 'in~']], [['core'], ['in', 'out']]),
    'lm317': ([['core'], ['in', 'out']], [[('in', 'out~'), 'core']]),
    'opamp_noninv': ([['sig', 'core', 'buf', 'out'], ['in', 'sup']], [[('in', 'sup'), 'core', ('sig~', 'buf', 'out')]]),
    'led': ([['core~', 'in~']], [['in'], ['core']]),
}


def flip(p):
    """(rot, mirror) ของอุปกรณ์เมื่อกลับซ้ายขวาทั้งก้อน"""
    if p.lib_id.startswith('power:'):
        return p.rot, p.mirror
    rot = -p.rot % 360
    if p.lib_id in UPRIGHT:
        return rot, None
    if p.lib_id.startswith(FLAT):
        return (rot + 180) % 360, None
    if p.rot:
        raise ValueError(f'{p.ref}: กลับด้านอุปกรณ์ที่หมุนอยู่ไม่ได้')
    return 0, None if p.mirror else 'y'


def _text_box(s, at, justify):
    w = 1.15 * len(s)
    x = at[0] - (w if justify == 'right' else 0 if justify == 'left' else w / 2)
    return x, at[1] - .9, x + w, at[1] + .9


def _join(found):
    return min(b[0] for b in found), min(b[1] for b in found), max(b[2] for b in found), max(b[3] for b in found)


def body_box(p):
    """กรอบของตัวอุปกรณ์รวมขา (ไม่รวมข้อความ)"""
    from .svg import primitives
    xs, ys = [p.at[0]], [p.at[1]]
    for g in primitives(load()[p.lib_id], p):
        if g[0] == 'circle':
            (x, y), r = g[1], g[2]
            pts = [(x - r, y - r), (x + r, y + r)]
        elif g[0] == 'arc':
            pts = []
        else:
            pts = g[1] if g[0] == 'poly' else [g[1], g[2]]
        xs += [q[0] for q in pts]
        ys += [q[1] for q in pts]
    return min(xs), min(ys), max(xs), max(ys)


def text_boxes(p):
    from .kicad_out import _field_style, _text_spots
    ref_at, val_at, justify = _text_spots(p)
    justify = _field_style(p, justify)[1]
    out = [] if p.ref.startswith('#') else [_text_box(p.ref, ref_at, justify)]
    return out + [_text_box(p.value, val_at, justify)]


def label_box(lb):
    return _text_box(lb.text, (lb.at[0], lb.at[1] - .9), 'right' if lb.rot == 180 else 'left')


def boxes(t):
    """[(ชื่อ, กรอบ)] ของทุกอย่างที่ไม่ควรทับกัน: ตัวอุปกรณ์ ข้อความ ป้ายชื่อเส้น"""
    out = []
    for p in t.parts:
        out.append(((p.ref, p.unit), body_box(p)))
        out += [((p.ref, p.unit, i), b) for i, b in enumerate(text_boxes(p))]
    return out + [(('label', lb.text, lb.at), label_box(lb)) for lb in t.labels]


def overlap(a, b, slack=.25):
    return min(a[2], b[2]) - max(a[0], b[0]) > slack and min(a[3], b[3]) - max(a[1], b[1]) > slack


def arrange(t, n):
    """ย้ายก้อนตามผัง n (1 หรือ 2) แก้ตำแหน่งใน t โดยตรง"""
    def members(name):
        return ([p for p in t.parts if p.block == name], [i for i, b in enumerate(t.wire_blocks) if b == name],
                [lb for lb in t.labels if lb.block == name])

    def box(name):
        parts, wires, labels = members(name)
        found = [b for p in parts for b in (body_box(p), *text_boxes(p))] + [label_box(lb) for lb in labels]
        found += [(min(x for x, _ in t.wires[i]), min(y for _, y in t.wires[i]),
                   max(x for x, _ in t.wires[i]), max(y for _, y in t.wires[i])) for i in wires]
        return _join(found)

    def apply(name, fx, fy):
        parts, wires, labels = members(name)
        move = lambda q: (round(fx(q[0]), 2), round(fy(q[1]), 2))
        for p in parts:
            p.at = move(p.at)
        for i in wires:
            t.wires[i] = [move(q) for q in t.wires[i]]
        for lb in labels:
            lb.at = move(lb.at)

    def mirror(name):
        parts, _, labels = members(name)
        for p in parts:
            p.rot, p.mirror = flip(p)
            p.text_left = not p.text_left
        for lb in labels:
            lb.rot = 180 - lb.rot
        apply(name, lambda x: 80 * G - x, lambda y: y)

    names = {p.block for p in t.parts}
    snap = lambda v: math.ceil(v / G - 1e-6) * G
    top = 10 * G
    for row in ROWS[t.circuit][n - 1]:
        left, bottom = 10 * G, top
        for cell in row:
            y, right = top, left
            for item in (cell if isinstance(cell, tuple) else (cell,)):
                name = item.rstrip('~')
                if name not in names:
                    continue
                if item.endswith('~'):
                    mirror(name)
                b = box(name)
                dx, dy = snap(left - b[0]), snap(y - b[1])
                apply(name, lambda x, d=dx: x + d, lambda v, d=dy: v + d)
                right = max(right, b[2] + dx + GAP)
                y = b[3] + dy + GAP
                bottom = max(bottom, y)
            left = right
        top = bottom
    placed = {i.rstrip('~') for row in ROWS[t.circuit][n - 1] for c in row for i in (c if isinstance(c, tuple) else (c,))}
    assert names <= placed, names - placed
    return t
