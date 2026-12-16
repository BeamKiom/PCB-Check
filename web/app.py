"""เว็บตรวจ PCB: python -m web"""
import logging
import secrets
import threading
import time
from dataclasses import asdict
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from pcb_checker.circuits import CircuitTable, board_line, find_circuits, is_indicator_led
from pcb_checker.currents import ground_guess
from pcb_checker.interpret import guess_circuits, guess_currents, net_roles, summary_lines
from pcb_checker.llm_format import facts, ic_items
from pcb_checker.parts import Table
from pcb_checker.placement import check_placement
from pcb_checker.rules import Limits
from pcb_checker.wiring import check_wiring

from . import jobs

MAX_UPLOAD = 20 * 2**20
KEEP_SECONDS, KEEP_BOARDS = 55 * 60, 40
WORKERS = threading.BoundedSemaphore(2)  # งานหนักพร้อมกันได้ 2 งาน ที่เหลือต่อคิว
TABLE = Table.load()
CIRCUITS = CircuitTable.load()
NO_DESIGN = 'การต่อวงจร: ไม่ได้แนบไฟล์โปรเจกต์'
CIRCUIT_FAILED = 'ชื่อวงจรและระยะวาง: ตรวจไม่สำเร็จในบอร์ดนี้'

app = FastAPI(title='PCB Checker', docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(GZipMiddleware, minimum_size=1000)
_boards, _lock = {}, threading.Lock()  # {id: (เวลาที่ใช้ล่าสุด, board)} อยู่ใน RAM เท่านั้น


class Rail(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    groups: list[int] = Field(min_length=1, max_length=5000)
    amps: float | None = Field(default=None, gt=0, le=100, allow_inf_nan=False)
    guessed: bool = False  # ค่ามาจากการเดาและผู้ใช้ไม่ได้แก้


class CheckRequest(BaseModel):
    rails: list[Rail] = Field(default=[], max_length=200)


def forget_old():
    with _lock:
        for k in [k for k, (t, _) in _boards.items() if time.monotonic() - t > KEEP_SECONDS]:
            del _boards[k]


def _cleaner():
    while True:
        time.sleep(60)
        forget_old()


threading.Thread(target=_cleaner, daemon=True).start()


def _save(board):
    now, key = time.monotonic(), secrets.token_urlsafe(16)
    with _lock:
        while len(_boards) >= KEEP_BOARDS:
            del _boards[min(_boards, key=lambda k: _boards[k][0])]
        _boards[key] = now, board
    return key


def _load(key):
    with _lock:
        found = _boards.get(key)
        if not found or time.monotonic() - found[0] > KEEP_SECONDS:
            raise HTTPException(404, 'บอร์ดนี้หมดเวลาแล้ว อัปโหลดใหม่อีกครั้ง')
        _boards[key] = time.monotonic(), found[1]
        return found[1]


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
    return {'id': _save(saved), **drawing, 'roles': roles,
            'parts': {n: sorted({f'{r} ({v})' if v else r for r, _, v in pins})[:12] for n, pins in nets},
            'roles_by': 'model' if nets and by_model == len(nets) else 'mixed' if by_model else 'rules',
            'has_design': info['has_design'], 'guesses': guesses, 'capacity': capacity,
            'advice': advice, 'advice_skipped': advice_skipped,
            'circuits': circuits, 'board_line': line, 'placement_ok': placement_ok}


def _circuits(info, roles):
    """วงจรจากตาราง + ที่โมเดลบอก, และผลตรวจระยะวาง (spec 4.1–4.3)"""
    limits = Limits.load()
    pins, boxes = info['pins'], info['boxes']
    found = find_circuits(pins, roles, CIRCUITS, limits.volt_tolerance) + guess_circuits(ic_items(pins, roles), CIRCUITS)
    found.sort(key=lambda f: (f.by != 'table', is_indicator_led(f), f.ref))
    place, ok, skipped = check_placement(pins, roles, CIRCUITS, limits.place_good_mm, limits.place_ok_mm,
                                         limits.place_switch_mm)
    out = [{**asdict(f), 'boxes': [boxes[r] for r in (f.ref, *f.parts) if r in boxes]} for f in found]
    return out, board_line(found), ok, skipped, place


@app.post('/api/boards/{key}/check')
def check(key: str, body: CheckRequest):
    names = [r.name.strip().lower() for r in body.rails]
    if len(set(names)) < len(names) or '' in names:
        raise HTTPException(400, 'ชื่อเส้นไฟต้องไม่ว่างและไม่ซ้ำกัน')
    report, skipped, caps = _run(jobs.check, _load(key), [{**r.model_dump(), 'name': r.name.strip()} for r in body.rails])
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


app.mount('/', StaticFiles(directory=Path(__file__).with_name('static'), html=True))
