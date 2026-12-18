"""เว็บตรวจ PCB: python -m web"""
import io
import logging
import zipfile
import secrets
import threading
import time
from dataclasses import asdict
from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from pcb_checker.circuits import CircuitTable, board_line, find_circuits, is_indicator_led
from pcb_checker.currents import ground_guess
from pcb_checker.interpret import guess_circuits, guess_currents, net_roles, summary_lines
from pcb_checker.llm_format import facts, ic_items
from pcb_checker.parts import Table
from pcb_checker.placement import check_placement
from pcb_checker.reroute import ROUTE_LOCK
from pcb_checker.rules import Limits
from pcb_checker.wiring import check_wiring

from pcb_checker import design
from pcb_checker.design.layout import LAYOUTS
from pcb_checker.design.variants import VARIANTS, choose, options
from pcb_checker.design.easyeda_out import write_easyeda
from pcb_checker.design.kicad_out import project_zip
from pcb_checker.design.spec import CIRCUITS as CIRCUITS_DESIGN, check_spec, unknown_text

from . import jobs

MAX_UPLOAD = 20 * 2**20
KEEP_SECONDS, KEEP_BOARDS = 55 * 60, 40
WORKERS = threading.BoundedSemaphore(2)  # งานหนักพร้อมกันได้ 2 งาน ที่เหลือต่อคิว
TABLE = Table.load()
CIRCUITS = CircuitTable.load()
NO_DESIGN = 'การต่อวงจร: ไม่ได้แนบไฟล์โปรเจกต์'
FIX_WARNING = {
    'widened': ('ไฟล์นี้ไม่ตรงกับโปรเจกต์ EasyEDA ของคุณแล้ว ถ้าแก้ในโปรแกรมต่อ ให้แก้ตามรูปนี้ด้วย\n'
                'เว็บตรวจ PCB ขยายเฉพาะเส้นไฟที่แคบเกินกระแส ไม่ได้ขยับอุปกรณ์หรือเส้นอื่น\n'
                'ควรเปิดดูใน Gerber viewer และตรวจกติกาของโรงงานก่อนสั่งผลิต\n'),
    'rerouted': ('ไฟล์นี้ไม่ตรงกับโปรเจกต์ EasyEDA ของคุณแล้ว ถ้าแก้ในโปรแกรมต่อ ให้ลากเส้นตามรูปนี้ด้วย\n'
                 'เว็บตรวจ PCB จัดเส้นใหม่ทั้งบอร์ดด้วย Freerouting โดยไม่ได้ขยับอุปกรณ์ เส้นทางจึงต่างจากเดิมทั้งหมด\n'
                 'ควรเปิดดูใน Gerber viewer ไล่ดูทุกเส้น และตรวจกติกาของโรงงานก่อนสั่งผลิต\n'),
}
ROUTE_WAIT = 120  # วินาที รอคนที่จัดเส้นอยู่ก่อน
CIRCUIT_FAILED = 'ชื่อวงจรและระยะวาง: ตรวจไม่สำเร็จในบอร์ดนี้'

app = FastAPI(title='PCB Checker', docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(GZipMiddleware, minimum_size=1000)
_boards, _lock = {}, threading.Lock()  # {id: (เวลาที่ใช้ล่าสุด, board)} อยู่ใน RAM เท่านั้น
_designs = {}  # ผลออกแบบวงจรแยกที่เก็บ กดออกแบบรัว ๆ จะได้ไม่ไล่บอร์ดที่อัปโหลดไว้ออก (รีวิว 18 ธ.ค.)


class Rail(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    groups: list[int] = Field(min_length=1, max_length=5000)
    amps: float | None = Field(default=None, gt=0, le=100, allow_inf_nan=False)
    guessed: bool = False  # ค่ามาจากการเดาและผู้ใช้ไม่ได้แก้


class CheckRequest(BaseModel):
    rails: list[Rail] = Field(default=[], max_length=200)


class RerouteRequest(CheckRequest):
    layer: Literal['bottom', 'top']


def forget_old():
    with _lock:
        for store in (_boards, _designs):
            for k in [k for k, (t, _) in store.items() if time.monotonic() - t > KEEP_SECONDS]:
                del store[k]


def _cleaner():
    while True:
        time.sleep(60)
        forget_old()


threading.Thread(target=_cleaner, daemon=True).start()


def _save(board, store=_boards):
    now, key = time.monotonic(), secrets.token_urlsafe(16)
    with _lock:
        while len(store) >= KEEP_BOARDS:
            del store[min(store, key=lambda k: store[k][0])]
        store[key] = now, board
    return key


def _load(key, store=_boards):
    with _lock:
        found = store.get(key)
        if not found or time.monotonic() - found[0] > KEEP_SECONDS:
            raise HTTPException(404, 'บอร์ดนี้หมดเวลาแล้ว อัปโหลดใหม่อีกครั้ง')
        store[key] = time.monotonic(), found[1]
        return found[1]


def _board(key):
    record = _load(key)
    if 'board' not in record:
        raise HTTPException(404, 'บอร์ดนี้หมดเวลาแล้ว อัปโหลดใหม่อีกครั้ง')
    return record


def _run(job, *args):
    if not WORKERS.acquire(timeout=120):
        raise HTTPException(503, 'มีคนใช้อยู่เยอะ ลองใหม่อีกครั้ง')
    try:
        return jobs.run(job, *args)
    except jobs.JobError as e:
        raise HTTPException(400, str(e)) from None
    finally:
        WORKERS.release()


def _read(file):
    data = file.file.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, 'ไฟล์ใหญ่เกิน 20 MB')
    return data


@app.middleware('http')
async def guard(request: Request, call_next):
    size = request.headers.get('content-length', '0')
    if not size.isdigit() or int(size) > 2 * MAX_UPLOAD + 10_000:
        return JSONResponse({'detail': 'ไฟล์ใหญ่เกิน 20 MB'}, 413)
    response = await call_next(request)
    response.headers['Content-Security-Policy'] = "default-src 'self'; frame-ancestors 'none'"
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['Cache-Control'] = 'no-cache'
    return response


# ฟังก์ชันด้านล่างเป็น def ธรรมดา FastAPI จึงรันใน thread แยก คนอื่นใช้เว็บต่อได้ระหว่างรอ
@app.post('/api/boards')
def upload(gerber: UploadFile = File(), design: UploadFile | None = File(default=None)):
    saved, drawing, nets, info = _run(jobs.open_board, _read(gerber), _read(design) if design else None)
    stem = Path(gerber.filename or 'gerber.zip').stem[:80] or 'gerber'
    roles, by_model = net_roles(nets)
    roles = dict(zip([n for n, _ in nets], roles))
    guesses, advice, advice_skipped = {}, [], [NO_DESIGN]
    if info['has_design']:
        found = guess_currents([(n, info['pins'].get(n, [])) for n in roles if roles[n] == 'power'], TABLE)
        found |= dict.fromkeys([n for n in roles if roles[n] == 'ground'], ground_guess(found))
        guesses = {n: asdict(g) for n, g in found.items() if g.amps is not None}
        advice, advice_skipped = check_wiring(info['pins'], roles, TABLE, info['boxes'])
        try:
            circuits, line, placement_ok, place_skipped, place = _circuits(info, roles)
        except Exception:  # ตัวตรวจวงจรพลาดเองต้องไม่ทำให้ทั้งหน้าใช้ไม่ได้
            logging.exception('circuit check failed')
            circuits, line, placement_ok, place_skipped, place = [], '', 0, [CIRCUIT_FAILED], []
        advice = [asdict(a) for a in advice + place]
        advice_skipped += place_skipped
    else:
        circuits, line, placement_ok = [], '', 0
    capacity = {n: {'width': round(w, 3), 'amps': round(a, 2)} for n, (w, a) in info['capacity'].items()
                if roles.get(n) in ('power', 'ground')}
    return {'id': _save({'board': saved, 'name': stem}), **drawing, 'roles': roles,
            'parts': {n: sorted({f'{r} ({v})' if v else r for r, _, v in pins})[:12] for n, pins in nets},
            'roles_by': 'model' if nets and by_model == len(nets) else 'mixed' if by_model else 'rules',
            'has_design': info['has_design'], 'guesses': guesses, 'capacity': capacity,
            'advice': advice, 'advice_skipped': advice_skipped,
            'circuits': circuits, 'board_line': line, 'placement_ok': placement_ok, 'reroute': info['reroute']}


def _circuits(info, roles):
    """วงจรจากตาราง + ที่โมเดลบอก, และผลตรวจระยะวาง (spec 4.1–4.3)"""
    limits = Limits.load()
    pins, boxes = info['pins'], info['boxes']
    found = find_circuits(pins, roles, CIRCUITS, limits.volt_tolerance)
    known = {f.ref for f in found}  # ออปแอมป์ที่โค้ดคำนวณเองแล้ว ไม่ต้องถามโมเดลซ้ำ
    found += [g for g in guess_circuits([i for i in ic_items(pins, roles) if i[0] not in known], CIRCUITS)]
    found.sort(key=lambda f: (f.by != 'table', is_indicator_led(f), f.ref))
    place, ok, skipped = check_placement(pins, roles, CIRCUITS, limits.place_good_mm, limits.place_ok_mm,
                                         limits.place_switch_mm)
    out = [{**asdict(f), 'boxes': [boxes[r] for r in (f.ref, *f.parts) if r in boxes]} for f in found]
    return out, board_line(found), ok, skipped, place


@app.post('/api/boards/{key}/check')
def check(key: str, body: CheckRequest):
    report, skipped, caps = _run(jobs.check, _board(key)['board'], _rails(body))
    return _check_result(report, skipped, caps)


def _rails(body):
    names = [r.name.strip().lower() for r in body.rails]
    if len(set(names)) < len(names) or '' in names:
        raise HTTPException(400, 'ชื่อเส้นไฟต้องไม่ว่างและไม่ซ้ำกัน')
    return [{**r.model_dump(), 'name': r.name.strip()} for r in body.rails]


def _check_result(report, skipped, caps):
    # ปัญหาที่อิงกระแสที่เดาและช่วงแคบผิดปกติเป็นข้อความสำเร็จรูป ไม่ส่งให้โมเดลสรุป
    fixed = [i for i in report.issues if i.guessed or i.rule == 'narrow_spot']
    found = facts([i for i in report.issues if not any(i is f for f in fixed)])
    lines, by_model = summary_lines(found)
    issues = [{**f, 'text': t} for f, t in zip(found, lines)]
    issues += [{'rule': i.rule, 'net': i.net, 'layer': i.layer, 'boxes': i.boxes, 'text': i.text} for i in fixed]
    if o := report.outline_open:  # ไม่ผ่านโมเดล เพราะโมเดลเทรนมาแค่ 5 ข้อ
        issues.append({'rule': 'outline_open', 'net': None, 'layer': None, 'boxes': o.boxes, 'text': o.text})
    return {'issues': issues, 'passed': report.passed, 'skipped': skipped,
            'capacity': {n: {'width': round(w, 3), 'amps': round(a, 2)} for n, (w, a) in caps.items()},
            'written_by': 'model' if by_model else 'rules'}


@app.post('/api/boards/{key}/widen')
def widen(key: str, body: CheckRequest):
    """ปุ่ม A (spec 4.4): ให้โหลดไฟล์ได้ก็ต่อเมื่อตรวจซ้ำผ่าน"""
    record = _board(key)
    return _fix_result(record, 'widened', *_run(jobs.widen_board, record['board'], _rails(body)))


@app.post('/api/boards/{key}/reroute')
def reroute(key: str, body: RerouteRequest):
    """ปุ่ม B (spec 4.4): Freerouting ใช้ CPU หนัก จึงจัดเส้นได้ทีละงาน"""
    record = _board(key)
    if not ROUTE_LOCK.acquire(timeout=ROUTE_WAIT):
        raise HTTPException(503, 'มีคนจัดเส้นอยู่ ลองใหม่อีกสักครู่')
    try:
        out = _run(jobs.reroute_board, record['board'], _rails(body), body.layer)
    finally:
        ROUTE_LOCK.release()
    return {**_fix_result(record, 'rerouted', *out), 'unrouted': out[0].unrouted}


def _fix_result(record, kind, done, problems, saved, drawing, rails, checked):
    ok = not problems and done.zip_bytes is not None
    download = _save({'fix': done.zip_bytes, 'name': record['name'], 'kind': kind}) if ok else None
    return {'ok': ok, 'problems': problems, 'download': download, 'untouched': done.untouched,
            'changed': [asdict(c) for c in done.changed], 'short': [{**asdict(s), 'box': [round(float(v), 3) for v in s.box]} for s in done.short],
            'id': _save({'board': saved, 'name': record['name']}) if saved else None,
            'drawing': drawing, 'rails': [{**r, 'groups': [int(g) for g in r['groups']]} for r in rails], 'check': _check_result(*checked) if checked else None}


@app.get('/api/fixes/{key}')
def fixed_zip(key: str):
    try:
        record = _load(key)
    except HTTPException:
        raise HTTPException(404, 'ไฟล์นี้หมดเวลาแล้ว กดขยายเส้นอีกครั้ง') from None
    if 'fix' not in record:
        raise HTTPException(404, 'ไม่พบไฟล์')
    buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(record['fix'])) as old, zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as new:
        for info in old.infolist():
            new.writestr(info.filename, old.read(info.filename))
        kind = record.get('kind', 'widened')
        new.writestr('อ่านก่อน.txt', FIX_WARNING[kind].encode('utf-8'))
    name = quote(f'{record["name"]}-{kind}.zip')
    return Response(buf.getvalue(), media_type='application/zip',
                    headers={'Content-Disposition': f"attachment; filename=\"{kind}.zip\"; filename*=UTF-8''{name}"})


# ---------- ออกแบบวงจรจากประโยค ----------

class DesignText(BaseModel):
    text: str = Field(min_length=1, max_length=300)


class DesignSpec(BaseModel):
    spec: dict
    variant: str | None = Field(default=None, max_length=20)      # ผู้ใช้กดเลือกแบบ
    layout: int = Field(default=0, ge=0, lt=LAYOUTS)
    turn: int | None = Field(default=None, ge=0, le=10 ** 6)      # ขอวงจรชนิดนี้มาแล้วกี่ครั้ง (หน้าเว็บจำ)
    text: str = Field(default='', max_length=300)                  # ประโยคที่พิมพ์ ใช้ช่วยเลือกแบบ
    after: tuple[str, Annotated[int, Field(ge=0, lt=LAYOUTS)]] | None = None   # "ขอแบบอื่น" ต่อจากหน้าตานี้


@app.post('/api/design/parse')
def design_parse(body: DesignText):
    spec, by = design.parse(body.text.strip())
    if spec.get('circuit') not in CIRCUITS_DESIGN:
        raise HTTPException(422, unknown_text())
    checked = check_spec(spec)
    return {'spec': spec, 'by': by, 'guessed': checked.guessed, 'problem': checked.problem}


@app.post('/api/design/build')
def design_build(body: DesignSpec):
    keys = options(body.spec)   # ว่างเมื่อสเปกใช้ไม่ได้ ให้ design.build บอกเหตุผลเอง
    circuit, variant, layout = body.spec.get('circuit'), body.variant or 'std', body.layout
    if keys:
        known = VARIANTS[circuit]
        if variant not in known or body.after and body.after[0] not in known:
            raise HTTPException(422, 'ไม่รู้จักแบบนี้ของวงจรที่ขอ')
        if body.after:
            looks = [choose(circuit, keys, n) for n in range(len(keys) * LAYOUTS)]
            variant, layout = looks[(looks.index(body.after) + 1) % len(looks)] if body.after in looks else looks[0]
        elif body.turn is not None:
            variant, layout = choose(circuit, keys, body.turn, body.text)
    switched = bool(keys) and variant not in keys
    d = design.build(body.spec, keys[0] if switched else variant, layout)
    if isinstance(d, str):
        raise HTTPException(422, d)
    p = d.picked
    key = _save({'design': d}, _designs)
    return {'key': key, 'spec': d.spec, 'guessed': d.guessed, 'values': p.values, 'actual': p.actual, 'text': p.text,
            'warn': p.warn, 'ok': d.verified.ok, 'check': d.verified.text, 'advice': d.verified.advice,
            'variant': d.variant, 'layout': d.layout, 'layouts': LAYOUTS, 'switched': switched,
            'variants': [[k, VARIANTS[circuit][k][0]] for k in keys],
            'svg': d.svg, 'steps': d.steps, 'title': d.template.title,
            'parts': [[x.ref, x.value] for x in d.template.parts if not x.ref.startswith('#') and x.unit == 1]}


@app.get('/api/design/{key}/download')
def design_download(key: str, format: Literal['kicad', 'easyeda'] = 'kicad'):
    try:
        record = _load(key, _designs)
    except HTTPException:
        raise HTTPException(404, 'วงจรนี้หมดเวลาแล้ว กดออกแบบอีกครั้ง') from None
    d = record.get('design')
    if d is None:
        raise HTTPException(404, 'ไม่พบวงจรนี้')
    if not d.verified.ok:
        raise HTTPException(409, 'ตัวคำนวณตรวจซ้ำไม่ตรง ไม่ให้โหลด')
    stem = d.template.circuit
    if format == 'easyeda':
        data, name, kind = write_easyeda(d.template, d.template.title).encode('utf-8'), f'{stem}-easyeda.json', 'application/json'
    else:
        data, name, kind = project_zip(d.template, stem, d.template.title), f'{stem}.zip', 'application/zip'
    return Response(data, media_type=kind, headers={'Content-Disposition': f'attachment; filename="{name}"'})


app.mount('/', StaticFiles(directory=Path(__file__).with_name('static'), html=True))
