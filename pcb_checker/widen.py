"""ปุ่ม A "ขยายเส้นที่แคบ": แก้หัวปากกาของคำสั่งวาดเส้นไฟใน Gerber เดิมโดยตรง (spec 4.4)

ขยายเท่านั้น ไม่ขยับ และไม่ทำให้อะไรแคบลง ทุกอย่างอื่นในไฟล์คงเดิม
ไฟล์ที่ไม่ได้แก้คัดลอกทั้งไบต์ ในไฟล์ที่แก้ เพิ่มแค่นิยามหัวปากกาใหม่ และคำสั่งเปลี่ยนหัวปากกาก่อน/หลังคำสั่งวาดที่ขยาย
(ไม่เขียนทั้งไฟล์ใหม่ด้วย gerbonara เพราะทำชื่อเส้น %TO และข้อมูลไฟล์ %TF หาย)
"""
import io
import math
import re
import warnings
import zipfile
from dataclasses import dataclass, field

from gerbonara import GerberFile
from gerbonara.apertures import CircleAperture
from shapely import STRtree
from shapely.ops import unary_union

from .rules import TOL, _box, _hole_limit, required_width

FAR = 1e6


@dataclass
class Change:
    net: str
    layer: str
    old: float
    new: float


@dataclass
class Short:
    """ท่อนที่ขยายได้ไม่ถึงความกว้างที่ต้องการ"""
    net: str
    layer: str
    got: float
    need: float
    box: tuple


@dataclass
class Widened:
    zip_bytes: bytes
    changed: list = field(default_factory=list)
    short: list = field(default_factory=list)
    untouched: list = field(default_factory=list)


def widen(zip_bytes, board, currents, limits):
    """currents: {ชื่อเส้น: แอมป์ หรือ None ถ้าไม่รู้}"""
    out = Widened(zip_bytes)
    out.untouched = [f'{n}: ไม่รู้กระแส จึงไม่ได้ขยาย' for n, a in currents.items() if not a]
    want = {n: required_width(a, limits) for n, a in currents.items() if a}

    # คำสั่งวาดที่แคบ คำสั่งเดียวอาจถูก clear ตัดเป็นหลายชิ้น จึงนับตาม src
    todo = {}
    for p in board.pieces:
        net = board.net_of(p)
        if p.kind == 'trace' and p.src and net in want and p.width < want[net] - TOL:
            todo.setdefault(p.src, (net, p.layer, p.width, p.center, p.group))

    trees = {}
    for layer in ('top', 'bottom'):
        here = [p for p in board.pieces if p.layer == layer]
        trees[layer] = here, STRtree([p.shape for p in here])
    added = []  # ท่อนที่ขยายแล้ว เป็นสิ่งกีดขวางของท่อนถัดไปทันที
    files, spots, bad_aperture, targets = {}, [], set(), {}
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as z:
        for src, (net, layer, width, center, group) in sorted(todo.items()):
            name, index = src
            if name not in files:
                with warnings.catch_warnings():
                    warnings.simplefilter('ignore')
                    files[name] = GerberFile.from_string(z.read(name).decode('utf-8', errors='replace'))
            obj = files[name].objects[index]
            if not isinstance(obj.aperture, CircleAperture):
                bad_aperture.add(net)
                continue
            need = want[net]
            room = _room(board, trees[layer], added, layer, center, group, need, limits)
            new = need if 2 * room >= need else math.floor(2 * room * 100) / 100
            if new > width + 1e-3:
                coords = list(center.coords)
                targets.setdefault(name, []).append((coords[0], coords[-1], new, Change(net, layer, width, new)))
                added.append((layer, group, center.buffer(new / 2, quad_segs=16)))
            got = max(width, new)
            if got < need - TOL:
                spots.append((net, layer, got, need, center.buffer(max(got, .2) / 2)))
    out.untouched += [f'{n}: เส้นใช้หัวปากกาไม่กลม ขยายอัตโนมัติไม่ได้ แก้เองในโปรแกรมออกแบบ' for n in sorted(bad_aperture)]
    new_files = {}
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as z:
        for name, items in targets.items():
            text, found = _patch(z.read(name).decode('utf-8', errors='replace'), items)
            new_files[name] = text.encode('utf-8')
            out.changed += [c for *_, c in found]
            lost = [c for *_, c in items if not any(c is f for *_, f in found)]
            out.untouched += [f'{c.net}: หาคำสั่งวาดท่อนนี้ในไฟล์ไม่เจอ จึงไม่ได้ขยาย' for c in lost]
    out.short = _merge(spots)
    if out.changed:
        out.zip_bytes = _rewrite(zip_bytes, new_files)
    return out


TOKEN = re.compile(r'%[^%]*%|[^%*]*\*')
WORD = re.compile(r'([GDXYIJ])([+-]?\d+)')


def _patch(text, items):
    """หาคำสั่ง D01 ที่ลากจาก start ไป end (mm) แล้วครอบด้วยการเปลี่ยนหัวปากกา คืน (ข้อความใหม่, รายการที่เจอ)"""
    fmt = re.search(r'%FS([LT])?A?X(\d)(\d)Y(\d)(\d)', text)
    trailing, ix, dx, iy, dy = (fmt[1] == 'T', int(fmt[2]), int(fmt[3]), int(fmt[4]), int(fmt[5])) if fmt else (False, 3, 4, 3, 4)
    scale = 25.4 if re.search(r'%MOIN', text) else 1.0
    tokens = TOKEN.findall(text)
    codes = [int(c) for c in re.findall(r'%ADD(\d+)', text)]
    next_code = max(codes + [9]) + 1
    sizes, found, insert = {}, [], {}  # insert: ลำดับ token -> (ก่อน, หลัง)

    def num(v, i, d):
        if trailing:
            sign = '-' if v.startswith('-') else ''
            v = sign + v.lstrip('+-').ljust(i + d, '0')
        return int(v) / 10 ** d * scale

    x = y = 0.0
    aperture, region, left = None, False, list(items)
    for n, tok in enumerate(tokens):
        if tok.startswith('%'):
            continue
        words = WORD.findall(tok)
        start, op = (x, y), None
        for w, v in words:
            if w == 'G' and int(v) == 36:
                region = True
            elif w == 'G' and int(v) == 37:
                region = False
            elif w == 'X':
                x = num(v, ix, dx)
            elif w == 'Y':
                y = num(v, iy, dy)
            elif w == 'D':
                if int(v) >= 10:
                    aperture = int(v)
                else:
                    op = int(v)
        if op != 1 or region or aperture is None:
            continue
        for item in left:
            a, b, width, _ = item
            if _near(start, a) and _near((x, y), b) or _near(start, b) and _near((x, y), a):
                key = round(width, 4)
                if key not in sizes:
                    sizes[key], next_code = next_code, next_code + 1
                insert[n] = (f'D{sizes[key]}*', f'D{aperture}*')
                found.append(item)
                left.remove(item)
                break
    if not found:
        return text, []
    defs = ''.join(f'%ADD{code}C,{w / scale:.6f}*%\n' for w, code in sizes.items())
    out, placed = [], False
    last_def = max((n for n, t in enumerate(tokens) if t.startswith('%AD') or t.startswith('%AM')), default=-1)
    # เขียนกลับจากข้อความเดิม เพื่อให้ช่องว่างและบรรทัดเหมือนเดิมทุกตัวอักษร
    pos = 0
    for n, m in enumerate(TOKEN.finditer(text)):
        out.append(text[pos:m.start()])
        if n in insert:
            out.append(insert[n][0] + '\n')
        out.append(m.group())
        if n in insert:
            out.append('\n' + insert[n][1])
        if n == last_def and not placed:
            out.append('\n' + defs.rstrip('\n'))
            placed = True
        pos = m.end()
    out.append(text[pos:])
    text = ''.join(out)
    if not placed:  # ไม่มีนิยามหัวปากกาเลย ใส่ก่อนคำสั่งแรก
        first = TOKEN.search(text)
        text = text[:first.start()] + defs + text[first.start():]
    return text, found


def _near(p, q):
    return abs(p[0] - q[0]) < 2e-3 and abs(p[1] - q[1]) < 2e-3


def _room(board, tree, added, layer, center, group, need, limits):
    """ระยะครึ่งความกว้างที่ขยายได้จากเส้นกึ่งกลาง ก่อนชิดทองแดงอื่น รู หรือขอบบอร์ด"""
    here, index = tree
    reach = center.buffer(need / 2 + max(limits.fix_gap_mm, limits.pth_hole_gap_mm) + .05)
    room = FAR
    for i in index.query(reach, 'intersects'):
        p = here[i]
        if p.group != group and not (board.net_of(p) and board.net_of(p) == board.group_names.get(group)):
            room = min(room, center.distance(p.shape) - limits.fix_gap_mm)
    for lay, g, shape in added:
        if lay == layer and g != group:
            room = min(room, center.distance(shape) - limits.fix_gap_mm)
    for hole in board.holes:
        if hole.plated and group in hole.groups:
            continue
        room = min(room, center.distance(hole.shape) - _hole_limit(hole, limits))
    if board.outline is not None:
        room = min(room, center.distance(board.outline) - limits.edge_gap_mm)
    return room


def _merge(spots):
    """ท่อนที่ขยายไม่ถึงและติดกัน รวมเป็นจุดเดียว จะได้ไม่ขึ้นซ้ำหลายบรรทัด"""
    out = []
    for key in sorted({(net, layer) for net, layer, *_ in spots}):
        mine = [s for s in spots if (s[0], s[1]) == key]
        for part in getattr(unary_union([s[4] for s in mine]), 'geoms', None) or [unary_union([s[4] for s in mine])]:
            members = [s for s in mine if s[4].intersects(part)]
            out.append(Short(*key, min(s[2] for s in members), members[0][3], _box(part)))
    return out


def _rewrite(zip_bytes, new_files):
    """zip ใหม่: ไฟล์ที่แก้ใช้เนื้อใหม่ ไฟล์อื่นคัดลอกทั้งไบต์ ลำดับเดิม"""
    buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as old, zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as new:
        for info in old.infolist():
            new.writestr(info.filename, new_files.get(info.filename, old.read(info.filename)))
    return buf.getvalue()


def verify_widened(old, new_zip, design, widened, limits):
    """ตรวจไฟล์ที่ขยายแล้วซ้ำเอง ไม่เชื่อขั้นตอนแก้ คืนรายการปัญหา ว่าง = ให้โหลดได้"""
    import tempfile
    from pathlib import Path

    from .easyeda import apply_design
    from .reader import BoardReadError, read_board
    from .rules import Report, _copper_gap, _edge_gap, _hole_gap

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / 'new.zip'
        path.write_bytes(new_zip)
        try:
            new = read_board(path)
        except BoardReadError as e:
            return [f'อ่านไฟล์ที่แก้แล้วไม่ได้ ({e})']
    if design is not None:
        apply_design(new, design)
    problems = []

    # การต่อวงจร: pad เดิมทุกตัวต้องอยู่กลุ่มเดียวกับเพื่อนเดิม และไม่ไปรวมกับเส้นอื่น
    def pads(board):
        return {(p.layer, round(p.shape.centroid.x, 2), round(p.shape.centroid.y, 2)): p.group
                for p in board.pieces if p.kind == 'pad'}
    before, after = pads(old), pads(new)
    merged = {}
    for spot, g in before.items():
        if spot in after:
            merged.setdefault(after[spot], set()).add(old.group_names.get(g) or f'#{g}')
    for names in merged.values():
        named = sorted(n for n in names if not n.startswith('#'))
        if len(named) > 1:
            problems.append(f'เส้น {" กับ ".join(named)} แตะกันแล้ว')
    if len({p.group for p in new.pieces}) != len({p.group for p in old.pieces}) and not problems:
        problems.append('จำนวนเส้นที่ต่อถึงกันเปลี่ยนไปจากเดิม อาจมีเส้นขาดหรือแตะกัน')

    # ความกว้างที่บอกว่าขยายแล้ว ต้องอ่านได้จริงจากไฟล์ใหม่
    for c in widened.changed:
        wide = [p for p in new.pieces if p.kind == 'trace' and p.layer == c.layer and new.net_of(p) == c.net
                and p.width >= c.new - TOL]
        if not wide:
            problems.append(f'{c.net}: ไฟล์ใหม่ไม่มีท่อนที่กว้าง {c.new:.2f} mm ตามที่ขยาย')
            break

    # ระยะห่าง: ต้องไม่มีจุดชิดใหม่ และจุดที่ชิดอยู่เดิมต้องไม่ชิดกว่าเดิม
    def spots(board):
        report = Report()
        for rule in (_copper_gap, _hole_gap, _edge_gap):
            rule(board, limits, report)
        found = {}
        for i in report.issues:
            key = (i.rule, i.layer, i.text.split(' ห่าง')[0])
            found[key] = min(found.get(key, FAR), i.measured)
        return found
    was = spots(old)
    for key, gap in spots(new).items():
        if key not in was or gap < was[key] - TOL:
            problems.append(f'ไฟล์ใหม่มีจุดที่ชิดเกินไป: {key[2]} ห่าง {gap:.2f} mm')
    return problems
