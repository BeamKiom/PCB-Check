"""เขียน schematic KiCad 9 (version 20250114) โปรเจกต์ และไลบรารีสัญลักษณ์ จากแม่แบบ"""
import io
import json
import uuid
import zipfile

from .sexpr import Quoted, dump, q
from .symbols import load
from .templates import junctions, segments

VERSION = '20250114'


def _id():
    return str(uuid.uuid4())


def _font(hide=False, justify=None):
    j = f' (justify {justify})' if justify else ''
    return f'(effects (font (size 1.27 1.27)){j}{" (hide yes)" if hide else ""})'


def _prop(name, value, at, hide=False, justify=None, angle=0):
    return f'(property {q(name)} {q(value)} (at {at[0]:g} {at[1]:g} {angle}) {_font(hide, justify)})'


def _field_style(p, justify):
    """KiCad หมุนและกลับด้านข้อความตามอุปกรณ์: อุปกรณ์ที่หมุน 90° เก็บมุม 90 เพื่อให้แสดงแนวนอน
    และไม่ตั้งชิดซ้าย/ขวา (KiCad จะกลับด้านการชิดตามการหมุน) ใช้กึ่งกลางแทน"""
    if p.rot or p.mirror:
        return (90 if p.rot in (90, 270) else 0), None
    return 0, justify


def _text_spots(p):
    """ตำแหน่งข้อความ ref/ค่า ข้างอุปกรณ์ (มุมมองที่อ่านง่าย ไม่หมุนตาม)"""
    x, y = p.at
    if p.lib_id.startswith('power:'):
        up = p.lib_id == 'power:VCC'
        return (x, y), ((x, y - 3.81) if up else (x, y + 3.81)), None
    if p.lib_id in ('Timer:NE555P',):
        return (x - 7.62, y - 11.43), (x - 7.62, y + 11.43), 'left'
    if p.lib_id.startswith('Regulator_Linear:'):
        return (x, y - 6.35), (x, y - 3.81), None
    if p.lib_id == 'Amplifier_Operational:LM358':
        return ((x + 2.54, y - 5.08), (x + 2.54, y - 3.3), 'left') if p.unit in (1, 2) else ((x - 3.81, y - 1.27), (x - 3.81, y + 1.27), 'right')
    if p.lib_id.startswith('Connector:'):
        side = 2.54 if p.mirror == 'y' else -2.54
        return (x - side, y - 2.54), (x - side, y + 5.08), None
    if p.lib_id == 'Device:R_Potentiometer' and p.rot in (90, 270):   # แกนกลางอยู่ด้านบน: ข้อความไว้ด้านล่าง
        return (x, y + 3.3), (x, y + 5.1), None
    if p.lib_id.startswith('Switch:'):   # ก้านปุ่มยื่นออกด้านเดียว ข้อความด้านนั้นต้องถอยออก
        down = p.rot == 180
        return (x, y - (2.5 if down else 4.6)), (x, y + (4.6 if down else 2.5)), None
    if p.lib_id.startswith('Diode_Bridge:'):
        return (x + 5.08, y - 5.08), (x + 5.08, y - 3.3), 'left'
    if p.lib_id.startswith('Transistor_'):
        return (x + 5.08, y - 1.27), (x + 5.08, y + 1.27), 'left'
    sideways = p.lib_id.startswith(('Diode:', 'Device:LED', 'Switch:'))   # สัญลักษณ์ที่วางแนวนอนเมื่อไม่หมุน
    if (p.rot in (90, 270)) != sideways:   # วางแนวนอน: ข้อความบน/ล่าง
        return (x, y - 3.3), (x, y + 3.3), None
    if p.rot or p.mirror:   # ตั้งตรงแต่หมุนอยู่: ข้อความกึ่งกลาง ห่างจากตัวให้พอ
        dx = -6.35 if p.text_left else 6.35
        return (x + dx, y - 1.27), (x + dx, y + 1.27), None
    if p.text_left:
        return (x - 2.54, y - 1.27), (x - 2.54, y + 1.27), 'right'
    return (x + 2.54, y - 1.27), (x + 2.54, y + 1.27), 'left'


def _placed(p, sym, sheet, stem):
    ref_at, val_at, justify = _text_spots(p)
    angle, justify = _field_style(p, justify)
    power = p.ref.startswith('#')
    pins = ''.join(f'(pin {q(n)} (uuid {q(_id())}))' for n in sym.pins if sym.unit_of[n] in (0, p.unit))
    mirror = f' (mirror {p.mirror})' if p.mirror else ''
    return (f'(symbol (lib_id {q(p.lib_id)}) (at {p.at[0]:g} {p.at[1]:g} {p.rot}){mirror} (unit {p.unit})'
            f' (exclude_from_sim no) (in_bom {"no" if power else "yes"}) (on_board {"no" if power else "yes"}) (dnp no)'
            f' (uuid {q(_id())})'
            f' {_prop("Reference", p.ref, ref_at, hide=power, justify=justify, angle=angle)}'
            f' {_prop("Value", p.value, val_at, justify=justify, angle=angle)}'
            f' {_prop("Footprint", p.footprint, p.at, hide=True)}'
            f' {_prop("Datasheet", "~", p.at, hide=True)}'
            f' {pins}'
            f' (instances (project {q(stem)} (path {q("/" + sheet)} (reference {q(p.ref)}) (unit {p.unit})))))')


def _pretty(text):
    """จัดย่อหน้าให้อ่านง่ายแบบไฟล์ที่ KiCad เขียนเอง"""
    from .sexpr import parse
    return dump(parse(text)) + '\n'


def write_sch(t, title, stem='design'):
    syms = load()
    sheet = _id()
    used = list(dict.fromkeys(p.lib_id for p in t.parts))
    body = [f'(version {VERSION})', '(generator "pcb_checker")', '(generator_version "9.0")', f'(uuid {q(sheet)})',
            '(paper "A4")', f'(title_block (title {q(t.title_en or title)}) (comment 1 "Auto-designed from a sentence; values re-checked by the web calculator"))',
            '(lib_symbols ' + ' '.join(syms[u].text for u in used) + ')']
    for p in junctions(t):
        body.append(f'(junction (at {p[0]:g} {p[1]:g}) (diameter 0) (color 0 0 0 0) (uuid {q(_id())}))')
    for a, b, _ in segments(t):
        body.append(f'(wire (pts (xy {a[0]:g} {a[1]:g}) (xy {b[0]:g} {b[1]:g})) (stroke (width 0) (type default)) (uuid {q(_id())}))')
    for lb in t.labels:
        justify = 'right bottom' if lb.rot == 180 else 'left bottom'
        body.append(f'(label {q(lb.text)} (at {lb.at[0]:g} {lb.at[1]:g} {lb.rot}) (fields_autoplaced yes) '
                    f'{_font(justify=justify)} (uuid {q(_id())}))')
    for p in t.parts:
        body.append(_placed(p, syms[p.lib_id], sheet, stem))
    body += ['(sheet_instances (path "/" (page "1")))', '(embedded_fonts no)']
    return _pretty('(kicad_sch ' + ' '.join(body) + ')')


def write_lib(t):
    """ไลบรารีสัญลักษณ์ที่ใช้ (ชื่อไม่มีคำนำหน้าไลบรารี) ให้โปรแกรมที่นำเข้าไฟล์ KiCad หาสัญลักษณ์เจอ"""
    syms = load()
    out = []
    for lib_id in dict.fromkeys(p.lib_id for p in t.parts):
        tree = list(syms[lib_id].tree)
        tree[1] = Quoted(lib_id.split(':', 1)[1])
        out.append(dump(tree))
    return _pretty(f'(kicad_symbol_lib (version 20241209) (generator "pcb_checker") (generator_version "9.0") {" ".join(out)})')


def project_zip(t, stem, title):
    pro = {'meta': {'filename': f'{stem}.kicad_pro', 'version': 1}, 'schematic': {'legacy_lib_dir': '', 'legacy_lib_list': []}}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr(f'{stem}.kicad_sch', write_sch(t, title, stem))
        z.writestr(f'{stem}.kicad_pro', json.dumps(pro, indent=2))
        z.writestr(f'{stem}.kicad_sym', write_lib(t))
    return buf.getvalue()
