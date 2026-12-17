"""ปุ่ม B "จัดเส้นใหม่ทั้งบอร์ด": ส่ง pad จากไฟล์ EasyEDA ให้ Freerouting ลากใหม่ (spec 4.4)

ต่อยอดจากตัวทดลองใน spikes/autoroute (ดู README ที่นั่นสำหรับปัญหาที่เจอ)
"""
import json
import os
import re
import subprocess
import tempfile
import threading
from dataclasses import dataclass, field
from pathlib import Path

from shapely.geometry import LineString, MultiPoint
from shapely.ops import polygonize, unary_union

from .rules import required_width

UNIT = 0.254  # EasyEDA ใช้หน่วย 10 mil
SIDE = {'1': 'top', '2': 'bottom', '11': 'all'}
MAX_NETS = 30  # การตัดสินใจของผู้ออกแบบ: เกินนี้ Freerouting อาจใช้เวลานานเกิน 60 วินาที
LAYER_TH = {'top': 'ด้านบน', 'bottom': 'ด้านล่าง'}


@dataclass
class Pad:
    ref: str
    number: str
    net: str
    x: float
    y: float
    side: str            # top, bottom, all
    kind: str            # circle, poly, oval
    size: float = 0      # เส้นผ่านศูนย์กลาง (circle) หรือความกว้าง (oval)
    pts: list = field(default_factory=list)  # มุม (poly) หรือปลายสองข้าง (oval) พิกัดจริง
    hole: float = 0      # เส้นผ่านศูนย์กลางรู


@dataclass
class Layout:
    pads: list
    outline: list         # [[(x, y)]] เส้นขอบบอร์ดทีละเส้น
    tracks: list          # [(layer, width, [(x, y)], net)] ลายเดิม
    vias: int = 0
    areas: int = 0        # พื้นทองแดง (COPPERAREA)


def _mm(x, y):
    return float(x) * UNIT, -float(y) * UNIT


def _pairs(text):
    v = text.split()
    return [_mm(v[i], v[i + 1]) for i in range(0, len(v) - 1, 2)]


def read_layout(data):
    """อ่าน pad ลายเดิม และขอบบอร์ดจาก .json ของ EasyEDA Standard พิกัดเดียวกับ easyeda.read_design"""
    shapes = json.loads(data.decode('utf-8-sig'))['shape']
    lay = Layout([], [], [])
    for shape in shapes:
        parts, ref = shape.split('#@$'), None
        if shape.startswith('LIB~'):
            texts = [c.split('~') for c in parts[1:]]
            ref = next((t[10] for t in texts if t[0] == 'TEXT' and t[1] == 'P' and len(t) > 10), '?')
            parts = parts[1:]
        for c in (p.split('~') for p in parts):
            if c[0] == 'PAD' and ref:
                lay.pads.append(_pad(c, ref))
            elif c[0] == 'TRACK' and not ref and len(c) > 4:
                pts = _pairs(c[4])
                if c[2] == '10':
                    lay.outline.append(pts)
                elif c[2] in ('1', '2') and len(pts) > 1:
                    lay.tracks.append((SIDE[c[2]], float(c[1]) * UNIT, pts, c[3]))
            elif c[0] == 'VIA':
                lay.vias += 1
            elif c[0] == 'COPPERAREA':
                lay.areas += 1
    return lay


def _pad(c, ref):
    shape, (x, y) = c[1], _mm(c[2], c[3])
    w, h = float(c[4]) * UNIT, float(c[5]) * UNIT
    pad = Pad(ref, c[8], c[7], x, y, SIDE.get(c[6], 'all'), 'circle', hole=float(c[9] or 0) * UNIT * 2)
    if shape == 'ELLIPSE':
        pad.size = min(w, h)
    elif shape == 'OVAL':
        pad.kind, pad.size, pad.pts = 'oval', min(w, h), _pairs(c[10])
    else:  # RECT, POLYGON: มุมอยู่ใน c[10]
        pad.kind, pad.size, pad.pts = 'poly', min(w, h), _pairs(c[10])
    return pad


def reroute_options(board, layout):
    """ปุ่ม B กดได้ไหม และชั้นไหนเลือกได้ (spec 4.4: ไม่เกิน 30 เส้น ไม่มีพื้นทองแดง ไม่มี via)"""
    nets = {p.net for p in layout.pads if p.net}
    reason = None
    if layout.areas or any(p.kind == 'region' for p in board.pieces):
        reason = 'บอร์ดนี้มีพื้นทองแดง จัดเส้นใหม่ทั้งบอร์ดไม่ได้ ลองปุ่มขยายเส้นแทน'
    elif layout.vias:
        reason = f'บอร์ดนี้มี via {layout.vias} จุด จัดเส้นใหม่ได้เฉพาะบอร์ดที่ไม่มี via'
    elif len(nets) > MAX_NETS:
        reason = f'บอร์ดนี้มี {len(nets)} เส้น จัดเส้นใหม่ได้ไม่เกิน {MAX_NETS} เส้น'
    blocked = {}
    for layer in ('bottom', 'top'):
        other = 'top' if layer == 'bottom' else 'bottom'
        smd = sorted({p.ref for p in layout.pads if p.net and p.side == other})
        if smd:
            blocked[layer] = f'มีขา SMD อยู่{LAYER_TH[other]} ({", ".join(smd[:5])}) ลาก{LAYER_TH[layer]}อย่างเดียวไปไม่ถึง'
    layers = [l for l in ('bottom', 'top') if l not in blocked]
    if not layers and not reason:
        reason = 'มีขา SMD ทั้งสองด้าน ต้องจัดเส้นแบบ 2 ชั้น'
    used = {l: sum(_length(pts) for lay, _, pts, _ in layout.tracks if lay == l) for l in layers}
    default = max(layers, key=lambda l: (used[l], l == 'bottom')) if layers else None
    return {'layers': layers, 'default': default, 'blocked': blocked, 'reason': reason}


def _length(pts):
    return sum(((x2 - x1) ** 2 + (y2 - y1) ** 2) ** .5 for (x1, y1), (x2, y2) in zip(pts, pts[1:]))


# ---------- ความกว้าง, DSN, Freerouting, SES ----------
MIN_SIGNAL = 0.25  # mm เส้นสัญญาณไม่แคบกว่านี้ (spec 4.4)
DSN_LAYER = {'top': 'F.Cu', 'bottom': 'B.Cu'}
LAYER_OF_DSN = {v: k for k, v in DSN_LAYER.items()}
ROUTE_LOCK = threading.Lock()  # Freerouting ใช้ CPU หนัก รันทีละงาน


def net_widths(layout, currents, limits):
    """เส้นไฟ: กว้างตามกระแส ไม่เกิน pad ที่เล็กสุดของเส้น (ท่อนที่ห่าง pad ปุ่ม A ขยายต่อทีหลัง)
    เส้นอื่น: กว้างเท่าลายเดิม ไม่ต่ำกว่า 0.25 mm"""
    out = {}
    for net in sorted({p.net for p in layout.pads if p.net}):
        smallest = min(p.size for p in layout.pads if p.net == net)
        if currents.get(net):
            want = required_width(currents[net], limits)
        else:
            want = max([w for _, w, _, n in layout.tracks if n == net] + [MIN_SIGNAL])
        out[net] = min(want, smallest) if smallest > 0 else want
    return out


def outline_polygon(layout):
    lines = [LineString(o) for o in layout.outline if len(o) > 1]
    shapes = list(polygonize(unary_union(lines))) if lines else []
    if shapes:
        return max(shapes, key=lambda g: g.area)
    pts = [(p.x, p.y) for p in layout.pads]
    return MultiPoint(pts).convex_hull.buffer(5)


def write_dsn(layout, layers, widths, clearance):
    """Specctra DSN ใช้ชื่อแทน (N1, C1, …) กันชื่อเส้นที่มีช่องว่าง เครื่องหมายคำพูด หรือภาษาไทย
    คืน (ข้อความ, {ชื่อแทน: ชื่อเส้นจริง})"""
    um = lambda v: f'{v * 1000:.1f}'
    names = [DSN_LAYER[l] for l in layers]
    nets = sorted({p.net for p in layout.pads if p.net})
    net_id = {n: f'N{i + 1}' for i, n in enumerate(nets)}
    refs = sorted({p.ref for p in layout.pads})
    ref_id = {r: f'C{i + 1}' for i, r in enumerate(refs)}
    edge = outline_polygon(layout).exterior.coords
    out = ['(pcb board', '  (parser (host_cad "pcb-checker") (host_version "1"))', '  (resolution um 10)', '  (unit um)',
           '  (structure']
    out += [f'    (layer {n} (type signal) (property (index {i})))' for i, n in enumerate(names)]
    out.append('    (boundary (path pcb 0 ' + ' '.join(f'{um(x)} {um(y)}' for x, y in edge) + '))')
    if len(names) > 1:
        out.append('    (via "via")')
    out.append(f'    (rule (width {um(min(widths.values(), default=MIN_SIGNAL))}) (clearance {um(clearance)}))')
    out += ['  )', '  (placement']
    out += [f'    (component {ref_id[r]} (place {ref_id[r]} 0 0 front 0))' for r in refs]
    out += ['  )', '  (library']
    stacks = []
    for r in refs:
        out.append(f'    (image {ref_id[r]}')
        for i, p in enumerate(p for p in layout.pads if p.ref == r):
            out.append(f'      (pin ps_{ref_id[r]}_{i} p{i} {um(p.x)} {um(p.y)})')
            on = names if p.side == 'all' else [DSN_LAYER[p.side]] if DSN_LAYER[p.side] in names else []
            shapes = [_padshape(p, n, um) for n in on] or [f'(circle {names[0]} 1 0 0)']
            stacks.append(f'    (padstack ps_{ref_id[r]}_{i} ' + ' '.join(f'(shape {s})' for s in shapes) + ' (attach off))')
        out.append('    )')
    out += stacks
    if len(names) > 1:
        out.append('    (padstack "via" ' + ' '.join(f'(shape (circle {n} 800 0 0))' for n in names) + ' (attach off))')
    out += ['  )', '  (network']
    for n in nets:
        pins = [f'{ref_id[r]}-p{i}' for r in refs for i, p in enumerate(q for q in layout.pads if q.ref == r) if p.net == n]
        out.append(f'    (net {net_id[n]} (pins {" ".join(pins)}))')
    for n in nets:
        via = ' (circuit (use_via "via"))' if len(names) > 1 else ''
        out.append(f'    (class k{net_id[n]} {net_id[n]}{via} (rule (width {um(widths[n])}) (clearance {um(clearance)})))')
    out += ['  )', '  (wiring)', ')']
    return '\n'.join(out), {v: k for k, v in net_id.items()}


def _padshape(p, layer, um):
    if p.kind == 'circle':
        return f'(circle {layer} {um(p.size)} 0 0)'
    rel = [(x - p.x, y - p.y) for x, y in p.pts]
    if p.kind == 'oval':
        return f'(path {layer} {um(p.size)} ' + ' '.join(f'{um(x)} {um(y)}' for x, y in rel) + ')'
    return f'(polygon {layer} 0 ' + ' '.join(f'{um(x)} {um(y)}' for x, y in rel) + ')'


def freerouting_cmd():
    """คำสั่งเรียก Freerouting จากตัวแปร PCB_FREEROUTING (.exe หรือ .jar) ไม่ตั้ง = ไม่มีปุ่ม B"""
    path = os.environ.get('PCB_FREEROUTING')
    if not path or not Path(path).exists():
        return None
    return ['java', '-jar', path] if path.lower().endswith('.jar') else [path]


def run_freerouting(dsn, cmd, timeout=60, neck=MIN_SIGNAL, passes=20):
    """คืนข้อความ .ses หรือ None ถ้าหมดเวลาหรือไม่ได้ผล ผลที่ค้างตอนหมดเวลาไม่เอามาใช้"""
    with tempfile.TemporaryDirectory() as tmp:
        src, ses = Path(tmp) / 'b.dsn', Path(tmp) / 'b.ses'
        src.write_text(dsn, encoding='utf-8')
        # ปิดการบีบเส้นอัตโนมัติ ไม่งั้นเส้นที่ลากไม่ผ่านจะถูกบีบเหลือ 0.15 mm โดยไม่บอก (spikes/autoroute/README.md)
        args = [*cmd, '-de', str(src), '-do', str(ses), f'--router.autorouter.max_passes={passes}',
                '--router.automatic_neckdown=false', f'--router.neck_width_um={neck * 1000:.0f}']
        try:
            subprocess.run(args, capture_output=True, timeout=timeout, cwd=tmp)
        except subprocess.TimeoutExpired:
            return None
        except OSError:
            return None
        return ses.read_text(encoding='utf-8', errors='replace') if ses.exists() else None


def read_ses(text, names):
    """คืน (wires, vias) wire = (ชั้น, กว้าง mm, [(x, y)], ชื่อเส้นจริง), via = (x, y, ชื่อเส้นจริง)"""
    res = re.search(r'\(resolution um (\d+)\)', text)
    scale = 1 / (int(res.group(1)) * 1000) if res else 1e-4
    wires, vias = [], []
    for net, body in re.findall(r'\(net "?([^"\s)]+)"?\s*((?:\((?:wire|via)[^()]*(?:\([^()]*\)[^()]*)*\)\s*)*)', text):
        real = names.get(net, net)
        for layer, w, pts in re.findall(r'\(path (\S+) (\d+(?:\.\d+)?)\s+([-\d.\s]+)\)', body):
            v = [float(s) * scale for s in pts.split()]
            wires.append((LAYER_OF_DSN.get(layer, layer), float(w) * scale, list(zip(v[::2], v[1::2])), real))
        for x, y in re.findall(r'\(via \S+ (-?\d+(?:\.\d+)?) (-?\d+(?:\.\d+)?)', body):
            vias.append((float(x) * scale, float(y) * scale, real))
    return wires, vias
