"""อ่านชื่อเส้น ขาอุปกรณ์ และตำแหน่ง pad จากไฟล์ .kicad_pcb ให้ใช้แบบเดียวกับไฟล์ต้นฉบับ EasyEDA"""
import math
import re
from pathlib import Path

from .easyeda import Design, DesignReadError, Pin

TOKEN = re.compile(r'"((?:[^"\\]|\\.)*)"|([()])|([^\s()"]+)')
LAYERS = {'F.Cu': ('top',), 'B.Cu': ('bottom',), '*.Cu': ('top', 'bottom')}


PACKAGE_SUFFIX = re.compile(r'_(TO|DIP|SOT|SOIC|SOP|TSSOP|MSOP|QFN|DPAK|D2PAK|PDIP|SIP|TO92|TO220)[-_A-Z0-9]*$', re.I)


def part_value(value):
    """KiCad มักใส่ตัวถังต่อท้ายชื่อรุ่น เช่น LM317_TO-220 ตัดออกให้ตารางอุปกรณ์จับได้"""
    return PACKAGE_SUFFIX.sub('', value).strip() or value


def parse(text):
    """แปลง s-expression เป็น list ซ้อนกัน"""
    stack = [[]]
    for m in TOKEN.finditer(text):
        if m[2] == '(':
            stack.append([])
        elif m[2] == ')':
            done = stack.pop()
            stack[-1].append(done)
        else:
            stack[-1].append(m[1].replace('\\"', '"') if m[1] is not None else m[3])
    return stack[0][0]


def _get(node, key):
    return next((c for c in node if isinstance(c, list) and c and c[0] == key), None)


def _all(node, *keys):
    return [c for c in node if isinstance(c, list) and c and c[0] in keys]


def _layers(node):
    names = (_get(node, 'layers') or [])[1:] or (_get(node, 'layer') or [])[1:]
    return tuple(sorted({side for n in names for side in LAYERS.get(n, ())}, key=('top', 'bottom').index))


def _net(node, table):
    net = _get(node, 'net')
    if not net or len(net) < 2:
        return ''
    name = net[-1] if len(net) > 2 else table.get(net[1], net[1])
    return '' if name.startswith('unconnected-') else name


def footprint_info(fp):
    """{Reference, Value} ของ footprint ทั้งแบบใหม่ (property) และแบบเก่า (fp_text)"""
    prop = {c[1]: c[2] for c in _all(fp, 'property') if len(c) > 2}
    return prop | {c[1].capitalize(): c[2] for c in _all(fp, 'fp_text') if len(c) > 2}


def read_kicad(path):
    path = Path(path)
    if not path.exists():
        raise DesignReadError(f'ไม่พบไฟล์ {path}')
    text = path.read_text(encoding='utf-8-sig', errors='replace')
    if not text.lstrip().startswith('(kicad_pcb'):
        raise DesignReadError(f'{path.name}: ไฟล์นี้ไม่ใช่ .kicad_pcb')
    try:
        root = parse(text)
    except IndexError as e:
        raise DesignReadError(f'{path.name}: อ่านไฟล์ .kicad_pcb ไม่ได้ ไฟล์อาจไม่ครบ') from e
    table = {c[1]: c[2] for c in _all(root, 'net') if len(c) > 2}
    design = Design()
    for fp in _all(root, 'footprint', 'module'):
        info = footprint_info(fp)
        ref, value = info.get('Reference', '?'), part_value(info.get('Value', ''))
        at = (_get(fp, 'at') or ['at', 0, 0])[1:]
        fx, fy, rot = float(at[0]), float(at[1]), math.radians(float(at[2]) if len(at) > 2 else 0)
        seen = set()
        for pad in _all(fp, 'pad'):
            px, py = (float(v) for v in (_get(pad, 'at') or ['at', 0, 0])[1:3])
            x = fx + px * math.cos(rot) + py * math.sin(rot)
            y = -(fy - px * math.sin(rot) + py * math.cos(rot))  # KiCad แกน y ชี้ลง Gerber ชี้ขึ้น
            size = (_get(pad, 'size') or ['size', 0, 0])[1:3]
            half = max(float(s) for s in size) / 2
            old = design.boxes.get(ref, (x - half, y - half, x + half, y + half))
            design.boxes[ref] = (min(old[0], x - half), min(old[1], y - half), max(old[2], x + half), max(old[3], y + half))
            design.anchors.append((x, y))
            net, layers = _net(pad, table), _layers(pad)
            if net and layers:
                design.marks.append((x, y, layers, net))
            if net and (pad[1], net) not in seen:
                seen.add((pad[1], net))
                func = _get(pad, 'pinfunction')
                design.pins.setdefault(net, []).append(Pin(ref, pad[1], value, func[1] if func else '', at=(x, y)))
    for via in _all(root, 'via'):
        x, y = (float(v) for v in _get(via, 'at')[1:3])
        design.anchors.append((x, -y))
        net = _net(via, table)
        if net:
            design.marks.append((x, -y, _layers(via) or LAYERS['*.Cu'], net))
    for seg in _all(root, 'segment', 'arc'):
        points = [_get(seg, k) for k in ('mid', 'start', 'end')]
        a, b = (p for p in points[1:])
        if not a or not b:
            continue
        mid = points[0] or ['mid', (float(a[1]) + float(b[1])) / 2, (float(a[2]) + float(b[2])) / 2]
        net, layers = _net(seg, table), _layers(seg)
        if net and layers:
            design.marks.append((float(mid[1]), -float(mid[2]), layers, net))
    for net in design.pins:
        design.pins[net].sort()
    return design
