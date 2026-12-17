"""ปุ่ม B "จัดเส้นใหม่ทั้งบอร์ด": ส่ง pad จากไฟล์ EasyEDA ให้ Freerouting ลากใหม่ (spec 4.4)

ต่อยอดจากตัวทดลองใน spikes/autoroute (ดู README ที่นั่นสำหรับปัญหาที่เจอ)
"""
import json
from dataclasses import dataclass, field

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
    outline: list         # [(x, y)]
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
                    lay.outline += pts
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
