"""อ่านไฟล์ Gerber จาก .zip หรือโฟลเดอร์ แล้วแปลงเป็น Board"""
import codecs
import re
import tempfile
import warnings
import zipfile
from pathlib import Path

import shapely
from gerbonara import ExcellonFile, GerberFile
from gerbonara import graphic_objects as go
from gerbonara import graphic_primitives as gp
from gerbonara.utils import MM
from shapely import STRtree
from shapely.geometry import LineString, MultiLineString, Point, Polygon
from shapely.ops import unary_union

from .board import Board, Hole, Piece

NO_NET = {'', 'N/C', 'NC'}
ARC_ERROR = 0.005  # mm ความคลาดเคลื่อนที่ยอมให้ตอนแปลงส่วนโค้งเป็นเส้นตรง


class BoardReadError(Exception):
    """อ่านบอร์ดไม่ได้ ข้อความแสดงให้ผู้ใช้เห็นได้เลย"""


def read_board(path):
    path = Path(path)
    if not path.exists():
        raise BoardReadError(f'ไม่พบไฟล์ {path}')
    if path.is_file() and not zipfile.is_zipfile(path):
        raise BoardReadError(f'{path.name} ไม่ใช่ไฟล์ .zip ของ Gerber')
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            if path.is_dir():
                return _load(path)
            with tempfile.TemporaryDirectory() as tmp:
                with zipfile.ZipFile(path) as z:
                    z.extractall(tmp)
                return _load(Path(tmp))
    except BoardReadError:
        raise
    except Exception as e:
        raise BoardReadError(f'อ่าน Gerber ใน {path.name} ไม่ได้ ({e})') from e


# เดาหน้าที่ไฟล์จากชื่อ ตามแบบของ KiCad และ EasyEDA
FILE_NAMES = [
    ('npth', r'npth.*\.(drl|xln|txt)$'),
    ('drill', r'\.(drl|xln)$'),
    ('top', r'f[._]cu\.\w+$|\.gtl$'),
    ('bottom', r'b[._]cu\.\w+$|\.gbl$'),
    ('inner', r'in\d+[._]cu\.\w+$|\.gp?\d+$'),
    ('outline', r'edge[._]cuts\.\w+$|\.gko$|\.gm1$'),
]


def _kind(path, text):
    """บอกว่าไฟล์นี้คือชั้นไหน เชื่อข้อมูลในไฟล์ (X2) ก่อนชื่อไฟล์"""
    if m := re.search(r'TF\.FileFunction,([^*]+)\*', text[:16384]):
        f = m[1].lower()
        if f.startswith('copper'):
            return 'top' if ',top' in f else 'bottom' if ',bot' in f else 'inner'
        if f.startswith('profile'):
            return 'outline'
        return None if 'FSLA' in text[:16384] else 'npth' if f.startswith('nonplated') else 'drill'
    for kind, pattern in FILE_NAMES:
        if re.search(pattern, path.name.lower()):
            return kind
    return None


def _load(folder):
    files = {}
    for path in sorted(p for p in folder.rglob('*') if p.is_file()):
        text = path.read_bytes().decode('utf-8', errors='replace')
        is_drill = 'M48' in text[:4096]
        if not is_drill and '%FS' not in text[:16384]:
            continue
        if (kind := _kind(path, text)) and is_drill == (kind in ('npth', 'drill')):
            files.setdefault(kind, []).append((path, text))
    for kind in ('top', 'bottom', 'outline'):
        if len(files.get(kind, [])) > 1:
            names = ', '.join(p.name for p, _ in files[kind])
            raise BoardReadError(f'มี Gerber ชั้นเดียวกันหลายไฟล์ ({names}) ใส่มาทีละบอร์ด')

    pieces = [p for side in ('top', 'bottom') for path, text in files.get(side, [])
              for p in _copper(side, GerberFile.from_string(text, filename=path), path.relative_to(folder).as_posix())]
    if not pieces:
        raise BoardReadError('ไม่พบชั้นทองแดงใน Gerber ชุดนี้')
    holes = [h for kind in ('drill', 'npth') for path, text in files.get(kind, [])
             for h in _holes(ExcellonFile.from_string(text, filename=path), kind == 'npth', pieces)]
    outline = [GerberFile.from_string(text, filename=path) for path, text in files.get('outline', [])]
    layers = sum(len(files.get(k, [])) for k in ('top', 'bottom', 'inner'))
    return Board(pieces, holes, _outline(outline[0]) if outline else None, layers, bool(holes))


def _copper(side, file, name=None):
    pieces = []
    for n, obj in enumerate(file.objects):
        shape = _clean(unary_union([_shape(p) for p in obj.to_primitives(MM)]))
        if shape.is_empty:
            continue
        if not obj.polarity_dark:
            if pieces:
                for i in STRtree([p.shape for p in pieces]).query(shape, 'intersects'):
                    pieces[i].shape = _clean(pieces[i].shape.difference(shape))
            continue
        attrs = obj.attrs if isinstance(obj.attrs, dict) else {}  # Region ของ gerbonara ไม่เก็บชื่อเส้นไว้
        net = _text(next(iter(attrs.get('.N', ())), ''))
        pins = ('.'.join(_text(t) for t in attrs['.P'][:2]),) if '.P' in attrs else ()
        kind = {go.Flash: 'pad', go.Region: 'region'}.get(type(obj), 'trace')
        width, center = None, None
        if kind == 'trace':
            width, center = obj.aperture.equivalent_width(MM), _center(obj.as_primitive(MM))
        pieces.append(Piece(side, kind, shape, None if net in NO_NET else net, pins, width, center, src=(name, n)))
    # แผ่นที่ถูก clear ตัดขาดต้องแยกเป็นคนละชิ้น ไม่อย่างนั้นจะนับว่าต่อกัน
    out = []
    for p in pieces:
        for part in shapely.get_parts(p.shape):
            if not part.is_empty:
                out.append(Piece(p.layer, p.kind, part, p.net, p.pins, p.width, p.center, src=p.src))
    return out


def _clean(shape):
    """ซ่อมรูปทรงที่ขอบทับตัวเอง และเก็บเฉพาะส่วนที่เป็นพื้นที่"""
    if not shape.is_valid:
        shape = shapely.make_valid(shape)
    if shape.geom_type == 'GeometryCollection':
        shape = unary_union([g for g in shape.geoms if g.area > 0])
    return shape


def _text(s):
    """Gerber เขียนอักขระพิเศษเป็น \\uXXXX"""
    return re.sub(r'\\u[0-9a-fA-F]{4}', lambda m: codecs.decode(m[0], 'unicode_escape'), s).strip()


def _center(prim):
    if isinstance(prim, gp.Arc):
        pts = [(s.x1, s.y1) for s in _arc_lines(prim)] + [(prim.x2, prim.y2)]
        return LineString(pts)
    return LineString([(prim.x1, prim.y1), (prim.x2, prim.y2)])


def _arc_lines(prim):
    # prim เก็บจุดศูนย์กลางแบบพิกัดจริง ส่วน go.Arc ใช้ระยะจากจุดเริ่ม
    arc = go.Arc(prim.x1, prim.y1, prim.x2, prim.y2, prim.cx - prim.x1, prim.cy - prim.y1, prim.clockwise, None, unit=MM)
    return arc.approximate(max_error=ARC_ERROR, unit=MM)


def _shape(prim):
    if isinstance(prim, gp.Circle):
        return Point(prim.x, prim.y).buffer(prim.r, quad_segs=16)
    if isinstance(prim, gp.Arc):
        return _center(prim).buffer(prim.width / 2, quad_segs=16)
    if isinstance(prim, gp.Line):
        if (prim.x1, prim.y1) == (prim.x2, prim.y2):
            return Point(prim.x1, prim.y1).buffer(prim.width / 2, quad_segs=16)
        return _center(prim).buffer(prim.width / 2, quad_segs=16)
    poly = prim.to_arc_poly().approximate_arcs(max_error=ARC_ERROR)
    return _clean(Polygon(poly.outline)) if len(poly.outline) > 2 else Polygon()


def _holes(file, unplated, pieces):
    tree = STRtree([p.shape for p in pieces])
    for obj in file.objects:
        shape = unary_union([_shape(p) for p in obj.to_primitives(MM)])
        plated = False if unplated else obj.plated
        if plated is None:
            # KiCad แบบรวมไฟล์รูไม่บอกว่าชุบไหม รูที่ไม่มีทองแดงล้อมถือว่าไม่ชุบ
            plated = len(tree.query(shape, 'intersects')) > 0
        yield Hole(shape, obj.aperture.equivalent_width(MM), plated)


def _outline(file):
    lines = []
    for obj in file.objects:
        if isinstance(obj, (go.Line, go.Arc)):
            line = _center(obj.as_primitive(MM))
            if line.length:
                lines.append(line)
        elif isinstance(obj, go.Region):
            lines.extend(_shape(p).exterior for p in obj.to_primitives(MM))
    return MultiLineString([list(line.coords) for line in lines]) if lines else None
