"""เขียน schematic EasyEDA Standard (ไฟล์ EasyEDA Source .json แบบที่ File → Export ของ Std ให้มา)
หน่วย EasyEDA 1 = 10 mil = 0.254 mm แกน y ชี้ลงเหมือน KiCad สัญลักษณ์แปลงจากกราฟิก KiCad ชุดเดียวกับ SVG"""
import json
import re
import uuid

from .kicad_out import _field_style, _text_spots
from .svg import primitives
from .symbols import load
from .templates import junctions, segments

UNIT = 0.254
EDITOR = '6.5.61'
PART, PIN, WIRE, TEXT = '#880000', '#880000', '#008800', '#000080'
PREFIX = {'Device:R_US': 'R', 'Device:C': 'C', 'Device:C_Polarized': 'C', 'Device:R_Potentiometer': 'RV',
          'Device:LED': 'D', 'Diode:1N4148': 'D', 'Diode:1N5822': 'D', 'Diode:1N4007': 'D', 'Diode_Bridge:KBU6A': 'BR', 'Switch:SW_Push': 'SW', 'Transistor_FET:IRF740': 'Q',
          'Connector:Screw_Terminal_01x02': 'J'}


class _Ids:
    def __init__(self):
        self.n = 0

    def __call__(self):
        self.n += 1
        return f'gge{self.n}'


def u(v):
    """mm → หน่วย EasyEDA ปัดให้สั้น"""
    return f'{round(v / UNIT, 2):g}'


def _xy(p):
    return f'{u(p[0])} {u(p[1])}'


def _rot(conn, body):
    """ทิศขา (จากตัวไปหาจุดต่อ): ขวา 0 ขึ้น 90 ซ้าย 180 ลง 270"""
    dx, dy = conn[0] - body[0], conn[1] - body[1]
    if abs(dx) >= abs(dy):
        return 0 if dx > 0 else 180
    return 270 if dy > 0 else 90


def _pin(g, ids, show_number):
    _, conn, body, name, number, show_name, inside = g
    rot = _rot(conn, body)
    cx, cy = conn
    mid = ((conn[0] + body[0]) / 2, (conn[1] + body[1]) / 2)
    anchor = 'end' if rot == 0 else 'start' if rot == 180 else 'middle'
    num_anchor = 'start' if rot == 0 else 'end' if rot == 180 else 'middle'
    text_rot = 270 if rot in (90, 270) else 0
    dot = conn
    return (f'P~show~0~{number}~{u(cx)}~{u(cy)}~{rot}~{ids()}~0'
            f'^^{u(cx)}~{u(cy)}'
            f'^^M {_xy(conn)} L {_xy(body)}~{PIN}'
            f'^^{1 if show_name else 0}~{u(inside[0])}~{u(inside[1] + 0.4)}~{text_rot}~{name if name != "~" else ""}~{anchor}~~~{PIN}'
            f'^^{1 if show_number else 0}~{u(mid[0])}~{u(mid[1] - 0.4)}~{text_rot}~{number}~{num_anchor}~~~{PIN}'
            f'^^0~{u(dot[0])}~{u(dot[1])}'
            f'^^0~M {_xy(conn)}')


def _fill(kind):
    return PART if kind == 'outline' else 'none'


def _text(kind, s, at, justify, ids):
    anchor = {'left': 'start', 'right': 'end'}.get(justify, 'middle')
    return f'T~{kind}~{u(at[0])}~{u(at[1] + 0.5)}~0~{TEXT}~Arial~~~~~comment~{s}~1~{anchor}~{ids()}~0~pinpart'


def _part(p, sym, ids):
    shapes = []
    ref_at, val_at, justify = _text_spots(p)
    justify = _field_style(p, justify)[1]
    shapes.append(_text('N', p.value, val_at, justify, ids))
    shapes.append(_text('P', p.ref, ref_at, justify, ids))
    numbers = 'hide' not in str([n for n in sym.tree if isinstance(n, list) and n[:1] == ['pin_numbers']])
    for g in primitives(sym, p):
        kind = g[0]
        if kind == 'poly':
            shapes.append(f'PL~{" ".join(_xy(q) for q in g[1])}~{PART}~1~0~{_fill(g[2])}~{ids()}~0')
        elif kind == 'rect':
            (x1, y1), (x2, y2) = g[1], g[2]
            x, y = min(x1, x2), min(y1, y2)
            shapes.append(f'R~{u(x)}~{u(y)}~~~{u(abs(x2 - x1))}~{u(abs(y2 - y1))}~{PART}~1~0~{_fill(g[3])}~{ids()}~0~')
        elif kind == 'circle':
            r = u(g[2])
            shapes.append(f'E~{u(g[1][0])}~{u(g[1][1])}~{r}~{r}~{PART}~1~0~{_fill(g[3])}~{ids()}~0')
        elif kind == 'arc':
            path = re.sub(r'-?\d+\.\d+', lambda m: u(float(m.group())), g[1])
            shapes.append(f'PT~{path}~{PART}~1~0~none~{ids()}~0')
        else:
            shapes.append(_pin(g, ids, numbers and sym.lib_id.split(':')[0] not in ('Device', 'Diode', 'Switch')))
    attrs = (f'package`{p.footprint.split(":")[-1]}`spicePre`{PREFIX.get(p.lib_id, "U")}`'
             f'Manufacturer Part`{p.value}`')
    head = f'LIB~{u(p.at[0])}~{u(p.at[1])}~{attrs}~0~0~{ids()}~{uuid.uuid4().hex}'
    return '#@$'.join([head] + shapes)


def _flag(p, ids):
    """สัญลักษณ์ไฟเลี้ยง: ชื่อเดียวกันต่อถึงกันทั้งแผ่นเหมือน KiCad"""
    x, y = p.at
    X, Y = u(x), u(y)
    if p.lib_id == 'power:GNDREF':
        lines = [f'{X} {Y} {X} {u(y + 2.54)}', f'{u(x - 2.29)} {u(y + 2.54)} {u(x + 2.29)} {u(y + 2.54)}',
                 f'{u(x - 1.52)} {u(y + 3.05)} {u(x + 1.52)} {u(y + 3.05)}', f'{u(x - 0.76)} {u(y + 3.56)} {u(x + 0.76)} {u(y + 3.56)}']
        kind, text = 'part_netLabel_gnD', f'GND~#000000~{u(x - 3.3)}~{u(y + 6.6)}~0~start'
    else:
        lines = [f'{X} {Y} {X} {u(y - 2.54)}', f'{u(x - 1.27)} {u(y - 2.54)} {u(x + 1.27)} {u(y - 2.54)}']
        kind, text = 'part_netLabel_VCC', f'{p.value}~#000000~{X}~{u(y - 3.6)}~0~middle'
    body = '^^'.join(f'PL~{ln}~#000000~1~0~transparent~{ids()}~0' for ln in lines)
    return f'F~{kind}~{X}~{Y}~0~{ids()}~~0^^{X}~{Y}^^{text}~1~Times New Roman~9pt~flag_{ids()}^^{body}'


def write_easyeda(t, title):
    syms = load()
    ids = _Ids()
    shapes = []
    for p in t.parts:
        shapes.append(_flag(p, ids) if p.lib_id.startswith('power:') else _part(p, syms[p.lib_id], ids))
    for a, b, _ in segments(t):
        shapes.append(f'W~{_xy(a)} {_xy(b)}~{WIRE}~1~0~none~{ids()}~0')
    for lb in t.labels:
        anchor = 'end' if lb.rot == 180 else 'start'
        dx = -0.5 if lb.rot == 180 else 0.5
        shapes.append(f'N~{u(lb.at[0])}~{u(lb.at[1])}~0~#0000ff~{lb.text}~{ids()}~{anchor}'
                      f'~{u(lb.at[0] + dx)}~{u(lb.at[1] - 0.6)}~Times New Roman~7pt~0')
    for x, y in junctions(t):
        shapes.append(f'J~{u(x)}~{u(y)}~2.5~#CC0000~{ids()}~0')
    name = t.title_en or title
    head = {'docType': '1', 'editorVersion': EDITOR, 'newgId': True, 'c_para': {'Prefix Start': '1'},
            'c_spiceCmd': 'null', 'hasIdFlag': True, 'uuid': uuid.uuid4().hex, 'x': '0', 'y': '0',
            'portOfADImportHack': '', 'importFlag': 0, 'transformList': ''}
    data = {'head': head, 'canvas': 'CA~1200~900~#FFFFFF~yes~#CCCCCC~5~1000~1000~line~5~pixel~5~0~0',
            'shape': shapes, 'BBox': {'x': 0, 'y': 0, 'width': 1200, 'height': 900}, 'colors': {}}
    doc = {'editorVersion': EDITOR, 'docType': '5', 'title': name, 'description': title,
           'colors': {}, 'schematics': [{'docType': '1', 'title': 'Sheet_1', 'description': '', 'dataStr': data}]}
    return json.dumps(doc, ensure_ascii=False)
