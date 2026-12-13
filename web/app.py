"""เว็บตรวจ PCB: python -m web"""
import secrets
import threading
import time
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from pcb_checker.interpret import net_roles, summary_lines
from pcb_checker.llm_format import facts

from . import jobs

MAX_UPLOAD = 20 * 2**20
KEEP_SECONDS, KEEP_BOARDS = 55 * 60, 40
WORKERS = threading.BoundedSemaphore(2)  # งานหนักพร้อมกันได้ 2 งาน ที่เหลือต่อคิว

app = FastAPI(title='PCB Checker', docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(GZipMiddleware, minimum_size=1000)
_boards, _lock = {}, threading.Lock()  # {id: (เวลาที่ใช้ล่าสุด, board)} อยู่ใน RAM เท่านั้น


class Rail(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    groups: list[int] = Field(min_length=1, max_length=5000)
    amps: float | None = Field(default=None, gt=0, le=100, allow_inf_nan=False)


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
    saved, drawing, nets = _run(jobs.open_board, _read(gerber), _read(design) if design else None)
    roles, by_model = net_roles(nets)
    return {'id': _save(saved), **drawing, 'roles': dict(zip([n for n, _ in nets], roles)),
            'parts': {n: sorted({f'{r} ({v})' if v else r for r, _, v in pins})[:12] for n, pins in nets},
            'roles_by': 'model' if nets and by_model == len(nets) else 'mixed' if by_model else 'rules'}


@app.post('/api/boards/{key}/check')
def check(key: str, body: CheckRequest):
    names = [r.name.strip().lower() for r in body.rails]
    if len(set(names)) < len(names) or '' in names:
        raise HTTPException(400, 'ชื่อเส้นไฟต้องไม่ว่างและไม่ซ้ำกัน')
    report, skipped = _run(jobs.check, _load(key), [{**r.model_dump(), 'name': r.name.strip()} for r in body.rails])
    found = facts(report.issues)
    lines, by_model = summary_lines(found)
    issues = [{**f, 'text': t} for f, t in zip(found, lines)]
    if o := report.outline_open:  # ไม่ผ่านโมเดล เพราะโมเดลเทรนมาแค่ 5 ข้อ
        issues.append({'rule': 'outline_open', 'net': None, 'layer': None, 'boxes': o.boxes, 'text': o.text})
    return {'issues': issues, 'passed': report.passed, 'skipped': skipped,
            'written_by': 'model' if by_model else 'rules'}


app.mount('/', StaticFiles(directory=Path(__file__).with_name('static'), html=True))
