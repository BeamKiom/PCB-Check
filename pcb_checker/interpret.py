"""ถามโมเดลว่าเส้นไหนเป็นไฟเลี้ยง และให้สรุปผลตรวจ ถ้าโมเดลไม่พร้อมหรือตอบผิดรูปแบบใช้กฎแทน

ตั้ง PCB_MODEL_URL เป็นที่อยู่ของเซิร์ฟเวอร์โมเดลแบบ OpenAI เช่น http://127.0.0.1:8092/v1
"""
import json
import logging
import os
import urllib.request

from .currents import reconcile
from .keywords import keyword_rule
from .llm_format import (BATCH, current_messages, nets_messages, parse_currents, parse_roles, summary_is_safe,
                         summary_messages, write_summary)
from .parts import estimate_board

log = logging.getLogger(__name__)


def ask(messages, timeout=60):
    """คืนคำตอบดิบ หรือ None ถ้าไม่มีโมเดลหรือเรียกไม่ได้"""
    url = os.environ.get('PCB_MODEL_URL')
    if not url:
        return None
    body = {'model': os.environ.get('PCB_MODEL_NAME', 'pcb'), 'messages': messages, 'temperature': 0, 'max_tokens': 512,
            'chat_template_kwargs': {'enable_thinking': False}}
    req = urllib.request.Request(url.rstrip('/') + '/chat/completions', json.dumps(body).encode(),
                                 {'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r)['choices'][0]['message']['content']
    except (OSError, ValueError, KeyError, IndexError, TypeError) as e:
        log.warning('เรียกโมเดลไม่ได้: %s', e)
        return None


def net_roles(nets):
    """nets: [(ชื่อ, [(ref, ขา, value)])] คืน ([role], จำนวนเส้นที่โมเดลเป็นคนตอบ)"""
    roles, by_model, alive = [], 0, True
    for i in range(0, len(nets), BATCH):
        part = nets[i:i + BATCH]
        text = ask(nets_messages(part)) if alive else None
        alive = text is not None  # เรียกไม่ติดครั้งเดียวก็เลิก ไม่ให้ผู้ใช้รอทีละรอบ
        got = parse_roles(text, len(part)) if text else None
        by_model += len(part) if got else 0
        roles += got or [keyword_rule(name) for name, _ in part]
    return roles, by_model


def guess_currents(nets, table):
    """nets: [(ชื่อ, [Pin])] คืน {ชื่อ: Guess} ถามโมเดลครั้งละ BATCH เส้น แล้วตรวจกับตารางทั้งบอร์ด"""
    board = estimate_board(dict(nets), table)
    out, alive = {}, True
    for i in range(0, len(nets), BATCH):
        part = nets[i:i + BATCH]
        text = ask(current_messages(part, table)) if alive else None
        alive = text is not None  # เรียกไม่ติดครั้งเดียวก็เลิก
        got = parse_currents(text, len(part)) if text else None
        for (name, pins), answer in zip(part, got or ['invalid'] * len(part)):
            out[name] = reconcile(answer, pins, table, board[name])
    return out


def summary_lines(found):
    """คืน ([ข้อความต่อข้อ], โมเดลเป็นคนเขียนไหม)"""
    text = ask(summary_messages(found)) if found else None
    ok = bool(text) and summary_is_safe(text, found)
    lines = (text if ok else write_summary(found)).strip().splitlines()
    return [s.split('. ', 1)[1] for s in lines if s.strip()] if found else [], ok
