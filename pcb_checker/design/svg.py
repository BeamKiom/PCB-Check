"""วาด schematic เป็น SVG จากแม่แบบและกราฟิกสัญลักษณ์ของ KiCad (หน่วย mm, y ชี้ลง)
อุปกรณ์แต่ละตัวเป็น <g class="part" data-step> และสายแต่ละท่อน <line class="wire" data-step> เรียงตามลำดับที่หน้าเว็บเล่น"""
import math
from html import escape

from .kicad_out import _field_style, _text_spots
from .sexpr import find, find_all
from .symbols import load, rotate
from .templates import junctions, pins_of

STYLE = ('.part path,.part line,.part circle,.part polyline{fill:none;stroke:var(--sch-part,#7a1f1f);stroke-width:.254;'
         'stroke-linecap:round;stroke-linejoin:round}.part .fill{fill:var(--sch-fill,#fffbe6)}'
         '.part .solid{fill:var(--sch-part,#7a1f1f)}.wire{stroke:var(--sch-wire,#1e7b34);stroke-width:.254;stroke-linecap:round}'
         '.junction{fill:var(--sch-wire,#1e7b34)}text{font-family:inherit;fill:var(--sch-text,#333)}'
         '.ref{fill:var(--sch-ref,#0b5394)}.value{fill:var(--sch-value,#333)}.pinname{font-size:1.1px;fill:var(--sch-pin,#555)}'
         '.label{fill:var(--sch-label,#7b1fa2)}')


def _tf(p, part):
    """จุดในไลบรารี → จุดบนแผ่น"""
    x, y = float(p[0]), -float(p[1])
    if part.mirror == 'y':
        x = -x
    dx, dy = rotate(x, y, part.rot)
    return part.at[0] + dx, part.at[1] + dy


def _pts(node, part):
    return [_tf((xy[1], xy[2]), part) for xy in find_all(find(node, 'pts'), 'xy')]


def _fill_kind(node):
    f = find(node, 'fill')
    return find(f, 'type')[1] if f and find(f, 'type') else 'none'


def arc_path(a, m, b):
    """ส่วนโค้งผ่าน 3 จุด → คำสั่ง path แบบ SVG (ใช้ได้ทั้ง SVG และ EasyEDA) ถ้าสามจุดอยู่แนวเดียวกันได้เส้นตรง"""
    ax, ay, bx, by, cx, cy = a[0], a[1], m[0], m[1], b[0], b[1]
    d = 2 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    if abs(d) < 1e-9:
        return f'M {ax:.3f} {ay:.3f} L {cx:.3f} {cy:.3f}'
    ux = ((ax * ax + ay * ay) * (by - cy) + (bx * bx + by * by) * (cy - ay) + (cx * cx + cy * cy) * (ay - by)) / d
    uy = ((ax * ax + ay * ay) * (cx - bx) + (bx * bx + by * by) * (ax - cx) + (cx * cx + cy * cy) * (bx - ax)) / d
    r = math.hypot(ax - ux, ay - uy)
    cross = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)
    sweep = 1 if cross > 0 else 0
    ang = lambda p: math.atan2(p[1] - uy, p[0] - ux)
    span = (ang(b) - ang(a)) % (2 * math.pi) if sweep else (ang(a) - ang(b)) % (2 * math.pi)
    large = 1 if span > math.pi else 0
    return f'M {ax:.3f} {ay:.3f} A {r:.3f} {r:.3f} 0 {large} {sweep} {cx:.3f} {cy:.3f}'


def primitives(sym, part):
    """กราฟิกของสัญลักษณ์บนแผ่น (mm) เป็นรายการกลาง ใช้ทั้ง SVG และ EasyEDA:
    ('poly', [จุด], fill) ('rect', จุด1, จุด2, fill) ('circle', ศูนย์กลาง, รัศมี, fill) ('arc', path)
    ('pin', จุดต่อ, ปลายด้านตัว, ชื่อขา, เลขขา, แสดงชื่อ, จุดวางชื่อ)   fill = none/background/outline"""
    out = []
    names = find(sym.tree, 'pin_names')
    show_names = 'hide' not in str(names)
    for sub in find_all(sym.tree, 'symbol'):
        unit, style = (int(x) for x in sub[1].rsplit('_', 2)[-2:])
        if unit not in (0, part.unit) or style not in (0, 1):
            continue
        for node in sub[2:]:
            if not isinstance(node, list):
                continue
            kind = node[0]
            if kind == 'polyline':
                out.append(('poly', _pts(node, part), _fill_kind(node)))
            elif kind == 'rectangle':
                a, b = (_tf((find(node, k)[1], find(node, k)[2]), part) for k in ('start', 'end'))
                out.append(('rect', a, b, _fill_kind(node)))
            elif kind == 'circle':
                c = _tf((find(node, 'center')[1], find(node, 'center')[2]), part)
                out.append(('circle', c, float(find(node, 'radius')[1]), _fill_kind(node)))
            elif kind == 'arc':
                a, m, b = (_tf((find(node, k)[1], find(node, k)[2]), part) for k in ('start', 'mid', 'end'))
                out.append(('arc', arc_path(a, m, b)))
            elif kind == 'pin':
                at, length = find(node, 'at'), float(find(node, 'length')[1])
                x, y, a = float(at[1]), float(at[2]), math.radians(float(at[3]))
                body = _tf((x + length * math.cos(a), y + length * math.sin(a)), part)
                name = find(node, 'name')[1]
                inside = _tf((x + (length + 0.9) * math.cos(a), y + (length + 0.9) * math.sin(a)), part)
                show = show_names and name not in ('~', '') and len(name) <= 4
                out.append(('pin', _tf((x, y), part), body, name, find(node, 'number')[1], show, inside))
    return out


_CLS = {'background': ' class="fill"', 'outline': ' class="solid"'}


def _graphics(sym, part):
    out = []
    for g in primitives(sym, part):
        kind = g[0]
        if kind == 'poly':
            pts = ' '.join(f'{x:.3f},{y:.3f}' for x, y in g[1])
            out.append(f'<polyline points="{pts}"{_CLS.get(g[2], "")}/>')
        elif kind == 'rect':
            (x1, y1), (x2, y2) = g[1], g[2]
            out.append(f'<path d="M{x1:.3f} {y1:.3f}H{x2:.3f}V{y2:.3f}H{x1:.3f}Z"{_CLS.get(g[3], "")}/>')
        elif kind == 'circle':
            out.append(f'<circle cx="{g[1][0]:.3f}" cy="{g[1][1]:.3f}" r="{g[2]:.3f}"{_CLS.get(g[3], "")}/>')
        elif kind == 'arc':
            out.append(f'<path d="{g[1]}"/>')
        else:
            _, p1, p2, name, _, show, inside = g
            out.append(f'<line x1="{p1[0]:.3f}" y1="{p1[1]:.3f}" x2="{p2[0]:.3f}" y2="{p2[1]:.3f}"/>')
            if show:
                anchor = 'middle' if abs(p2[0] - p1[0]) < 0.01 else ('start' if p2[0] > p1[0] else 'end')
                out.append(f'<text class="pinname" x="{inside[0]:.3f}" y="{inside[1] + 0.4:.3f}" '
                           f'text-anchor="{anchor}">{escape(name)}</text>')
    return out


def _text(cls, s, at, justify):
    anchor = {'left': 'start', 'right': 'end'}.get(justify, 'middle')
    return f'<text class="{cls}" x="{at[0]:.3f}" y="{at[1] + 0.5:.3f}" font-size="1.5" text-anchor="{anchor}">{escape(s)}</text>'


def render_svg(t, style=True):
    """style=False สำหรับหน้าเว็บ (CSP ไม่ให้ใช้ <style> ในหน้า สีจึงมาจาก style.css)"""
    syms = load()
    body, xs, ys = [], [], []
    step = 0
    for p in t.parts:
        sym = syms[p.lib_id]
        ref_at, val_at, justify = _text_spots(p)
        justify = _field_style(p, justify)[1]
        g = _graphics(sym, p)
        texts = [] if p.ref.startswith('#') else [_text('ref', p.ref, ref_at, justify)]
        texts.append(_text('value', p.value, val_at, justify))
        body.append(f'<g class="part" data-step="{step}" data-ref="{escape(p.ref)}">' + ''.join(g + texts) + '</g>')
        step += 1
        xs += [p.at[0], ref_at[0], val_at[0]]
        ys += [p.at[1], ref_at[1], val_at[1]]
    for w in t.wires:
        for a, b in zip(w, w[1:]):
            body.append(f'<line class="wire" data-step="{step}" x1="{a[0]:g}" y1="{a[1]:g}" x2="{b[0]:g}" y2="{b[1]:g}"/>')
            step += 1
            xs += [a[0], b[0]]
            ys += [a[1], b[1]]
    for x, y in junctions(t):
        body.append(f'<circle class="junction" cx="{x:g}" cy="{y:g}" r="0.5"/>')
    for lb in t.labels:
        anchor = 'end' if lb.rot == 180 else 'start'
        dx = -0.6 if lb.rot == 180 else 0.6
        body.append(f'<text class="label" x="{lb.at[0] + dx:g}" y="{lb.at[1] - 0.5:g}" font-size="1.5" '
                    f'text-anchor="{anchor}">{escape(lb.text)}</text>')
        xs.append(lb.at[0] + (-6 if lb.rot == 180 else 6))
    for *_, (x, y) in pins_of(t):
        xs.append(x)
        ys.append(y)
    pad = 6
    x0, y0, x1, y1 = min(xs) - pad, min(ys) - pad, max(xs) + pad, max(ys) + pad
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{x0:.2f} {y0:.2f} {x1 - x0:.2f} {y1 - y0:.2f}" '
            f'class="schematic" role="img" aria-label="{escape(t.title)}">'
            + (f'<style>{STYLE}</style>' if style else '') + ''.join(body) + '</svg>')
