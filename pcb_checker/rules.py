"""ตัวคำนวณ 5 ข้อ ตัวเลขทุกตัวในรายงานมาจากไฟล์นี้"""
import json
from dataclasses import dataclass, field
from pathlib import Path

import shapely
from shapely import Point, Polygon, STRtree
from shapely.ops import nearest_points, unary_union

LAYER_TH = {'top': 'ด้านบน', 'bottom': 'ด้านล่าง'}
MIL = 0.0254
TOL = 0.005  # mm ต่ำกว่าเกณฑ์ไม่ถึงเท่านี้ถือว่าผ่าน เป็นแค่การปัดเศษของไฟล์
JOIN = 0.02  # mm ปลายเส้นขอบบอร์ดที่ห่างกันไม่เกินเท่านี้ถือว่าต่อกัน


@dataclass
class Limits:
    copper_gap_mm: float
    via_hole_gap_mm: float
    pth_hole_gap_mm: float
    npth_hole_gap_mm: float
    edge_gap_mm: float
    pth_ring_mm: float
    via_ring_mm: float
    via_max_drill_mm: float
    copper_oz: float
    temp_rise_c: float
    min_narrow_length_mm: float  # คอเส้นที่สั้นกว่านี้ไม่เตือน เพราะระบายความร้อนเข้า pad ได้
    narrow_ratio: float          # เส้นไฟที่แคบกว่าสัดส่วนนี้ของความกว้างส่วนใหญ่ ถือว่าแคบผิดปกติ
    wiring_off: list = field(default_factory=list)  # กฎตรวจการต่อวงจรที่ปิดไว้ เพราะเตือนผิดบ่อย
    volt_tolerance: float = .05  # แรงดันจากสูตรห่างจากชื่อเส้นได้เท่านี้ (สัดส่วน) ถือว่าตรง
    place_good_mm: float = 5     # C ข้าง IC ไม่เกินนี้ = ใกล้ดี
    place_ok_mm: float = 15      # C ข้าง IC ไม่เกินนี้ = พอใช้ (ผ่าน) เกินนี้เตือน
    place_switch_mm: float = 10  # ไดโอด/ตัวเหนี่ยวนำของตัวแปลงไฟแบบสวิตชิ่ง เกินนี้เตือน
    fix_gap_mm: float = .3       # ระยะห่างที่ใช้ตอนขยายเส้นให้ (เผื่อบัดกรีมือ โรงงานทำได้ 0.1)

    @classmethod
    def load(cls, path=Path(__file__).with_name('limits.json')):
        return cls(**json.loads(Path(path).read_text(encoding='utf-8')))


@dataclass
class Issue:
    rule: str
    net: str | None
    layer: str
    measured: float
    required: float
    boxes: list     # [(x1, y1, x2, y2)] จุดที่ต้องตีกรอบ
    text: str
    guessed: bool = False  # อิงกระแสที่เดา ไม่ใช่ที่ผู้ใช้กรอก


@dataclass
class OpenOutline:
    boxes: list
    text: str


@dataclass
class Report:
    issues: list = field(default_factory=list)
    skipped: list = field(default_factory=list)  # เรื่องที่ไม่ได้ตรวจ พร้อมเหตุผล
    passed: list = field(default_factory=list)   # เรื่องที่ตรวจแล้วผ่าน พร้อมตัวเลข
    outline_open: OpenOutline | None = None


def required_width(amps, limits):
    """IPC-2221 ผิวนอก: I = 0.048 * dT^0.44 * A^0.725 (A เป็น mil^2)"""
    area = (amps / (0.048 * limits.temp_rise_c ** 0.44)) ** (1 / 0.725)
    return area / (1.378 * limits.copper_oz) * MIL


def max_current(width, limits):
    """กลับสูตร required_width: ลายกว้างเท่านี้ (mm) รับได้กี่ A"""
    area = width / MIL * 1.378 * limits.copper_oz
    return 0.048 * limits.temp_rise_c ** 0.44 * area ** 0.725


def _traces(board, net):
    return [p for p in board.pieces if p.kind == 'trace' and (board.net_of(p) or '').lower() == net.lower()]


def capacity(board, net, limits):
    """(ความกว้างแคบสุด mm, A ที่รับได้) จาก trace ที่ยาวพอ หรือ None ถ้าไม่มี"""
    long = [p.width for p in _traces(board, net) if p.center.length >= limits.min_narrow_length_mm]
    return (min(long), max_current(min(long), limits)) if long else None


def check_board(board, currents, limits, guessed=frozenset(), rails=()):
    """currents: {ชื่อเส้น: กระแสเป็นแอมป์} guessed: เส้นที่กระแสมาจากการเดา
    rails: เส้นไฟและกราวด์ที่ใช้ตรวจช่วงแคบผิดปกติ"""
    report = Report()
    if board.copper_layers > 2:
        report.skipped.append('ทองแดงชั้นใน: รองรับแค่บอร์ด 1-2 ชั้น')
    if not board.has_drill:
        report.skipped.append('ระยะถึงรูและวงทองแดงรอบรู: ไม่พบไฟล์เจาะรู')
    _power_width(board, currents, limits, report, set(guessed))
    _narrow_spot(board, rails, limits, report)
    _hole_gap(board, limits, report)
    _copper_gap(board, limits, report)
    _edge_gap(board, limits, report)
    _ring(board, limits, report)
    report.outline_open = _open_outline(board)
    _passed_rest(board, limits, report)
    return report


def _box(shape, pad=0.5):
    x1, y1, x2, y2 = shape.bounds
    return x1 - pad, y1 - pad, x2 + pad, y2 + pad


def _name(net):
    return net or 'ไม่ทราบชื่อ'


def _narrow_parts(here, thin, need, limits):
    """ช่วงของ trace ที่แคบกว่า need จริง ๆ และยาวพอ คืน ([ช่วง], ความกว้างแคบสุด) หรือ None
    เหลือเฉพาะทองแดงที่กว้างพอ (หด-ขยาย) เส้นเล็กที่ฝังในแผ่นหรือลายกว้างจึงไม่นับว่าแคบ"""
    r = need * 0.49
    wide = unary_union([p.shape for p in here]).buffer(-r).buffer(r * 1.02)
    pads = unary_union([p.shape for p in here if p.kind == 'pad'])
    narrow = unary_union([p.center for p in thin]).difference(wide).difference(pads)
    if narrow.is_empty:
        return None
    parts = [narrow.intersection(blob) for blob in shapely.get_parts(narrow.buffer(0.01))]
    parts = [s for s in parts if s.length >= limits.min_narrow_length_mm]
    if not parts:
        return None
    bad = unary_union(parts)
    # buffer เผื่อเส้นเฉียงที่ปัดเศษไม่ตรงกัน
    return parts, min(p.width for p in thin if p.center.buffer(0.01).intersection(bad).length > 0.05)


def _power_width(board, currents, limits, report, guessed):
    if not currents:
        report.skipped.append('ความกว้างเส้นไฟเลี้ยง: ยังไม่ได้ระบุกระแส')
    for net, amps in currents.items():
        guess = net in guessed
        pre, at = ('คาดว่า ', f'~{amps:g} A') if guess else ('', f'{amps:g} A')
        mine = [p for p in board.pieces if (board.net_of(p) or '').lower() == net.lower()]
        if not mine:
            report.skipped.append(f'ความกว้างเส้น {net}: ไม่พบเส้นชื่อนี้ในบอร์ด')
            continue
        need, before = required_width(amps, limits), len(report.issues)
        for layer in ('top', 'bottom'):
            here = [p for p in mine if p.layer == layer]
            thin = [p for p in here if p.kind == 'trace' and p.width < need]
            if not thin:
                continue
            found = _narrow_parts(here, thin, need, limits)
            if not found:
                continue
            parts, width = found
            report.issues.append(Issue(
                'power_width', net, layer, width, need, [_box(s) for s in parts],
                f'{pre}{net} {LAYER_TH[layer]} กว้าง {width:.2f} mm ควร ≥ {need:.2f} mm ที่ {at}', guess))
        if len(report.issues) == before:
            width = min((p.width for p in mine if p.kind == 'trace'), default=0)
            # เส้นเล็กที่ฝังในแผ่นทองแดงผ่านได้ แต่ความกว้างของมันไม่ใช่ความกว้างจริง จึงไม่แสดง
            shown = f'แคบสุด {width:.2f} mm' if width >= need else 'ทองแดงกว้างพอตลอดเส้น'
            report.passed.append(f'{pre}เส้นไฟ {net}: {shown} ต้องการ {need:.2f} mm ที่ {at}')


def _weighted_median(pairs):
    """pairs: [(ค่า, น้ำหนัก)]"""
    pairs, half, run = sorted(pairs), sum(w for _, w in pairs) / 2, 0
    for value, weight in pairs:
        run += weight
        if run >= half:
            return value
    return pairs[-1][0]


def _narrow_spot(board, rails, limits, report):
    for net in rails:
        mine = [p for p in board.pieces if (board.net_of(p) or '').lower() == net.lower()]
        for layer in ('top', 'bottom'):
            here = [p for p in mine if p.layer == layer]
            traces = [p for p in here if p.kind == 'trace']
            if not traces:
                continue
            main = _weighted_median([(p.width, p.center.length) for p in traces])
            thin = [p for p in traces if p.width < limits.narrow_ratio * main]
            found = thin and _narrow_parts(here, thin, limits.narrow_ratio * main, limits)
            if not found:
                continue
            parts, w = found
            report.issues.append(Issue(
                'narrow_spot', board.net_of(here[0]), layer, w, main, [_box(s) for s in parts],
                f'{board.net_of(here[0])} {LAYER_TH[layer]} มีช่วงแคบ {w:.2f} mm ขณะที่ส่วนใหญ่กว้าง {main:.2f} mm'))


def _hole_limit(hole, limits):
    if not hole.plated:
        return limits.npth_hole_gap_mm
    return limits.via_hole_gap_mm if hole.diameter <= limits.via_max_drill_mm else limits.pth_hole_gap_mm


def _hole_gap(board, limits, report):
    tree = STRtree([p.shape for p in board.pieces])
    for hole in board.holes:
        need = _hole_limit(hole, limits)
        worst = {}
        for i in tree.query(hole.shape, 'dwithin', need - TOL):
            p = board.pieces[i]
            own_pad = p.kind != 'trace' if not hole.plated else True
            if p.group in hole.groups and own_pad:
                continue
            gap = p.shape.distance(hole.shape)
            key = p.group, p.layer
            if key not in worst or gap < worst[key][0]:
                worst[key] = gap, p
        for gap, p in worst.values():
            net = board.net_of(p)
            report.issues.append(Issue(
                'hole_gap', net, p.layer, gap, need, [_box(hole.shape)],
                f'เส้น {_name(net)} {LAYER_TH[p.layer]} ห่างรู {hole.diameter:.2f} mm แค่ {gap:.2f} mm ควร ≥ {need:.2f} mm'))


def _copper_gap(board, limits, report):
    need = limits.copper_gap_mm
    for layer in ('top', 'bottom'):
        here = [p for p in board.pieces if p.layer == layer]
        if not here:
            continue
        shapes = [p.shape for p in here]
        worst = {}
        for a, b in STRtree(shapes).query(shapes, 'dwithin', need - TOL).T:
            p, q = here[a], here[b]
            net_p, net_q = board.net_of(p), board.net_of(q)
            if p.group >= q.group or (net_p and net_p == net_q):
                continue
            gap = p.shape.distance(q.shape)
            key = p.group, q.group
            if key not in worst or gap < worst[key][0]:
                worst[key] = gap, p, q
        for gap, p, q in worst.values():
            spot = unary_union(nearest_points(p.shape, q.shape))
            a, b = board.net_of(p), board.net_of(q)
            report.issues.append(Issue(
                'copper_gap', a or b, layer, gap, need, [_box(spot)],
                f'{_name(a)} กับ {_name(b)} {LAYER_TH[layer]} ห่างกัน {gap:.2f} mm ควร ≥ {need:.2f} mm'))


def _edge_gap(board, limits, report):
    if board.outline is None:
        report.skipped.append('ระยะถึงขอบบอร์ด: ไม่พบไฟล์ขอบบอร์ด')
        return
    need = limits.edge_gap_mm
    worst = {}
    for p in board.pieces:
        gap = p.shape.distance(board.outline)
        key = p.group, p.layer
        if gap < need - TOL and (key not in worst or gap < worst[key][0]):
            worst[key] = gap, p
    for gap, p in worst.values():
        net = board.net_of(p)
        report.issues.append(Issue(
            'edge_gap', net, p.layer, gap, need, [_box(nearest_points(p.shape, board.outline)[0])],
            f'ทองแดง {_name(net)} {LAYER_TH[p.layer]} ห่างขอบบอร์ด {gap:.2f} mm ควร ≥ {need:.2f} mm'))


def _ring(board, limits, report):
    found = {}  # รูแบบเดียวกันที่ผิดเหมือนกันรวมเป็นข้อเดียว
    tree = STRtree([p.shape for p in board.pieces])
    for hole in board.holes:
        if not hole.plated:
            continue
        need = limits.via_ring_mm if hole.diameter <= limits.via_max_drill_mm else limits.pth_ring_mm
        touching = [board.pieces[i] for i in tree.query(hole.shape, 'intersects')]
        for layer in ('top', 'bottom'):
            here = [p for p in touching if p.layer == layer]
            if not here:
                continue
            # เติมรูเจาะก่อน เผื่อโปรแกรมวาด pad เป็นวงแหวน
            copper = unary_union([p.shape for p in here])
            ring = hole.shape.distance(copper.union(hole.shape.buffer(-0.01)).boundary)
            if not copper.union(hole.shape.buffer(-0.01)).buffer(0.02).covers(hole.shape):
                ring = 0.0
            if ring < need - TOL:
                boxes = found.setdefault((round(hole.diameter, 2), round(ring, 2), need), {})
                boxes[_box(hole.shape)] = layer, board.net_of(here[0])
    for (diameter, ring, need), boxes in found.items():
        layer, net = next(iter(boxes.values()))
        report.issues.append(Issue(
            'ring', net, layer, ring, need, list(boxes),
            f'วงทองแดงรอบรู {diameter:.2f} mm เหลือ {ring:.2f} mm ควร ≥ {need:.2f} mm ({len(boxes)} จุด)'))


def _open_outline(board):
    """ขอบปิดเมื่อมีวงล้อมทองแดงส่วนใหญ่ไว้ เส้นเกินหรือช่องเจาะข้างในจึงไม่ทำให้เตือนผิด"""
    if board.outline is None:
        return None
    lines = list(board.outline.geoms)
    rings = shapely.get_parts(unary_union([s.buffer(JOIN / 2) for s in lines]))
    inside = unary_union([Polygon(hole) for ring in rings for hole in ring.interiors])
    if sum(inside.covers(p.shape.representative_point()) for p in board.pieces) * 2 >= len(board.pieces):
        return None
    ends = [(Point(c), n) for n, s in enumerate(lines) if not s.is_closed for c in (s.coords[0], s.coords[-1])]
    loose = [e for e, n in ends if all(e.distance(s) > JOIN for m, s in enumerate(lines) if m != n)]
    if len(loose) < 2:
        return None
    gap = max(min(a.distance(b) for b in loose if b is not a) for a in loose)
    spots = shapely.get_parts(unary_union([e.buffer(0.5) for e in loose]))
    return OpenOutline([_box(s, 0) for s in spots],
                       f'เส้นขอบบอร์ดไม่ปิด ปลายห่างกัน {gap:.2f} mm โรงงานอาจอ่านรูปบอร์ดผิด ให้วาดขอบให้บรรจบกัน')


def _passed_rest(board, limits, report):
    failed = {i.rule for i in report.issues}
    if board.holes and 'hole_gap' not in failed:
        report.passed.append(f'ทองแดงห่างรูเจาะพอ ทั้ง {len(board.holes)} รู')
    if 'copper_gap' not in failed:
        report.passed.append(f'ทองแดงคนละเส้นห่างกันอย่างน้อย {limits.copper_gap_mm:.2f} mm')
    if board.outline is not None and not report.outline_open:
        if 'edge_gap' not in failed:
            report.passed.append(f'ทองแดงห่างขอบบอร์ดอย่างน้อย {limits.edge_gap_mm:.2f} mm')
        report.passed.append('เส้นขอบบอร์ดปิดครบ')
    if any(h.plated for h in board.holes) and 'ring' not in failed:
        report.passed.append('วงทองแดงรอบรูหนาพอทุกรู')
