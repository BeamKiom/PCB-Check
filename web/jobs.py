"""งานหนักของเว็บ แต่ละงานรันใน process แยก ถ้าไฟล์ทำให้ค้างหรือกิน RAM จะล้มแค่งานนั้น"""
import io
import multiprocessing
import pickle
import tempfile
import zipfile
from multiprocessing.connection import wait
from pathlib import Path

import shapely

from pcb_checker.easyeda import DesignReadError, apply_design, read_design
from pcb_checker.kicad import read_kicad
from pcb_checker.reader import BoardReadError, read_board
from pcb_checker.rules import Limits, capacity, check_board
from pcb_checker.reroute import freerouting_cmd, read_layout, reroute, reroute_options
from pcb_checker.widen import verify_widened, widen

MAX_FILES, MAX_UNPACKED = 100, 100 * 2**20
MAX_MEMORY = 4 * 2**30
DETAIL = 0.01  # mm ความละเอียดของภาพ


class JobError(Exception):
    """ข้อความแสดงให้ผู้ใช้เห็นได้เลย"""


def run(job, *args, timeout=120):
    ctx = multiprocessing.get_context('spawn')
    ours, theirs = ctx.Pipe(duplex=False)
    p = ctx.Process(target=_child, args=(theirs, job, args), daemon=True)
    p.start()
    theirs.close()
    try:
        if not wait([ours, p.sentinel], timeout):
            raise JobError('บอร์ดนี้ใช้เวลานานเกินไป')
        if not ours.poll():  # process จบไปโดยไม่ได้ส่งผลกลับมา
            raise EOFError
        ok, value = ours.recv()
    except (EOFError, OSError):
        raise JobError('อ่านไฟล์นี้ไม่ได้ อาจใหญ่หรือซับซ้อนเกินไป') from None
    finally:
        p.kill()
        p.join()
        ours.close()
    if not ok:
        raise JobError(value)
    return value


def _child(pipe, job, args):
    try:
        import resource  # มีเฉพาะ Linux
        resource.setrlimit(resource.RLIMIT_AS, (MAX_MEMORY, MAX_MEMORY))
    except ImportError:
        pass
    try:
        pipe.send((True, job(*args)))
    except (BoardReadError, DesignReadError, JobError) as e:
        pipe.send((False, str(e)))


def _check_zip(data):
    try:
        files = zipfile.ZipFile(io.BytesIO(data)).infolist()
    except zipfile.BadZipFile:
        raise JobError('ไฟล์นี้ไม่ใช่ .zip ของ Gerber') from None
    if len(files) > MAX_FILES or sum(f.file_size for f in files) > MAX_UNPACKED:
        raise JobError('ไฟล์ใน .zip เยอะหรือใหญ่เกินไป')


def open_board(gerber, design=None):
    """คืน (board แบบ pickle, ข้อมูลสำหรับวาดภาพ, [(ชื่อเส้น, ขา)], ข้อมูลเพิ่ม)
    ข้อมูลเพิ่ม: has_design, capacity {ชื่อเส้น: (กว้าง mm, A)}, pins {ชื่อเส้น: [Pin]}, boxes {ref: กรอบ}"""
    _check_zip(gerber)
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / 'gerber.zip'
        path.write_bytes(gerber)
        board = read_board(path)
        board.gerber_zip, board.design, board.layout = gerber, None, None  # เก็บไว้ใช้ตอนแก้ ไม่ส่งกลับให้ผู้ใช้
        if design:
            kicad = design.removeprefix(b'\xef\xbb\xbf').lstrip()[:20].startswith(b'(kicad_pcb')  # ดูจากเนื้อไฟล์ ไม่ดูชื่อไฟล์
            path = Path(tmp) / ('design.kicad_pcb' if kicad else 'design.json')
            path.write_bytes(design)
            board.design = read_kicad(path) if kicad else read_design(path)
            apply_design(board, board.design)
            if not kicad:
                board.layout = read_layout(design)
    limits = Limits.load()
    caps = {n: c for n in board.net_names if (c := capacity(board, n, limits))}
    info = {'has_design': bool(design), 'capacity': caps, 'pins': board.net_pins, 'boxes': board.part_boxes,
            'reroute': reroute_options(board, board.layout) if board.layout and freerouting_cmd() else None}
    return pickle.dumps(board), _drawing(board), _nets(board), info


def _nets(board):
    pins = {name: [(p.ref, p.number, p.value) for p in ps] for name, ps in board.net_pins.items()}
    if not pins:  # Gerber X2 บอกขาแต่ไม่บอกเบอร์อุปกรณ์
        for piece in board.pieces:
            for pin in piece.pins:
                ref, _, number = pin.rpartition('.')
                pins.setdefault(board.net_of(piece), {})[ref, number, ''] = None
        pins = {name: list(ps) for name, ps in pins.items()}
    return [(name, pins.get(name, [])) for name in board.net_names]


def _path(shape):
    out = []
    for poly in shapely.get_parts(shape):
        if poly.geom_type != 'Polygon' or poly.is_empty:
            continue
        # ทิศของขอบนอกกับรูต้องตรงข้ามกัน ภาพจึงเจาะรูถูกเมื่อวาดแบบ nonzero
        poly = shapely.geometry.polygon.orient(poly)
        out += [_line(ring.coords) + 'Z' for ring in (poly.exterior, *poly.interiors)]
    return ''.join(out)


def _line(coords):
    return 'M' + 'L'.join(f'{x:.3f},{y:.3f}' for x, y in coords)


def _drawing(board):
    copper = {}
    for p in board.pieces:
        copper.setdefault((p.kind == 'pad', p.layer, p.group), []).append(_path(p.shape.simplify(DETAIL)))
    shapes = [p.shape for p in board.pieces] + ([board.outline] if board.outline is not None else [])
    return {
        'bounds': [round(float(v), 3) for v in shapely.total_bounds(shapes)],
        'copper': [{'layer': layer, 'group': int(g), 'pad': pad, 'path': ''.join(d)}
                   for (pad, layer, g), d in sorted(copper.items())],  # เรียงให้ pad วาดทับเส้น
        'holes': ''.join(_path(h.shape.simplify(DETAIL)) for h in board.holes),
        'outline': ''.join(_line(s.coords) for s in shapely.get_parts(board.outline)) if board.outline is not None else '',
        'names': {int(g): n for g, n in board.group_names.items()}}


def check(saved, rails):
    """rails: [{'name', 'groups', 'amps', 'guessed'}] คืน (Report, skipped, {ชื่อเส้น: (กว้าง mm, A)})"""
    board = pickle.loads(saved)  # ข้อมูลที่เซิร์ฟเวอร์สร้างเองเท่านั้น ไม่ได้มาจากผู้ใช้
    for r in rails:
        board.group_names.update(dict.fromkeys(r['groups'], r['name']))
    limits = Limits.load()
    guessed = {r['name'] for r in rails if r['amps'] and r.get('guessed')}
    report = check_board(board, {r['name']: r['amps'] for r in rails if r['amps']}, limits,
                         guessed=guessed, rails=[r['name'] for r in rails])
    skipped = list(report.skipped)
    if any(r['amps'] for r in rails):
        skipped += [f'ความกว้างเส้น {r["name"]}: ยังไม่ได้กรอกกระแส' for r in rails if not r['amps']]
    caps = {r['name']: c for r in rails if (c := capacity(board, r['name'], limits))}
    return report, skipped, caps


def widen_board(saved, rails):
    """ปุ่ม A: ขยายเส้นไฟที่แคบ ตรวจซ้ำ แล้วตรวจบอร์ดใหม่ทั้งบอร์ด
    คืน (Widened, ปัญหาจากการตรวจซ้ำ, board ใหม่แบบ pickle, ภาพ, เส้นไฟของบอร์ดใหม่, ผล check ของบอร์ดใหม่)"""
    board = pickle.loads(saved)
    if board.design is None:
        raise JobError('ต้องแนบไฟล์โปรเจกต์ก่อน จึงจะรู้ว่าเส้นไหนเป็นเส้นไฟ')
    for r in rails:
        board.group_names.update(dict.fromkeys(r['groups'], r['name']))
    limits = Limits.load()
    done = widen(board.gerber_zip, board, {r['name']: r['amps'] for r in rails}, limits)
    if not done.changed:
        return done, ['ไม่มีท่อนไหนที่ขยายได้'], None, None, [], None
    problems = verify_widened(board, done.zip_bytes, board.design, done, limits)
    return (done, problems, *_after(board, done.zip_bytes, rails))


def reroute_board(saved, rails, layer):
    """ปุ่ม B: จัดเส้นใหม่ทั้งบอร์ดด้วย Freerouting แล้วตรวจซ้ำ คืนรูปแบบเดียวกับ widen_board (Rerouted แทน Widened)"""
    board = pickle.loads(saved)
    cmd = freerouting_cmd()
    if board.layout is None or cmd is None:
        raise JobError('จัดเส้นใหม่ได้เฉพาะบอร์ดที่แนบไฟล์โปรเจกต์ EasyEDA (.json) และเครื่องนี้มี Freerouting')
    opts = reroute_options(board, board.layout)
    if opts['reason']:
        raise JobError(opts['reason'])
    if layer not in opts['layers']:
        raise JobError(opts['blocked'].get(layer, 'เลือกชั้นนี้ไม่ได้'))
    for r in rails:
        board.group_names.update(dict.fromkeys(r['groups'], r['name']))
    done = reroute(board.gerber_zip, board, board.design, board.layout, {r['name']: r['amps'] for r in rails if r['amps']},
                   layer, Limits.load(), cmd)
    if done.zip_bytes is None:
        return done, done.problems, None, None, [], None
    return (done, [], *_after(board, done.zip_bytes, rails))


def _after(board, zip_bytes, rails):
    """เปิดบอร์ดที่แก้แล้ว ย้ายเส้นไฟไปกลุ่มใหม่ แล้วตรวจทั้งบอร์ด คืน (board แบบ pickle, ภาพ, เส้นไฟใหม่, ผล check)"""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / 'gerber.zip'
        path.write_bytes(zip_bytes)
        new = read_board(path)
    new.gerber_zip, new.design, new.layout = zip_bytes, board.design, board.layout
    apply_design(new, board.design)
    moved = _group_map(board, new)
    new_rails = [{**r, 'groups': sorted({moved[g] for g in r['groups'] if g in moved})} for r in rails]
    new_rails = [r for r in new_rails if r['groups']]
    saved_new = pickle.dumps(new)
    return saved_new, _drawing(new), new_rails, check(saved_new, new_rails)


def _group_map(old, new):
    """กลุ่มทองแดงเดิม -> กลุ่มในบอร์ดใหม่ จับคู่จากจุดกลาง pad ที่ไม่ได้ขยับ"""
    spot = lambda p: (p.layer, round(p.shape.centroid.x, 2), round(p.shape.centroid.y, 2))
    after = {spot(p): p.group for p in new.pieces if p.kind == 'pad'}
    return {p.group: after[spot(p)] for p in old.pieces if p.kind == 'pad' and spot(p) in after}
