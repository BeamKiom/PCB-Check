"""ถามโมเดลว่าเส้นไหนเป็นไฟเลี้ยง และให้สรุปผลตรวจ ถ้าโมเดลไม่พร้อมหรือตอบผิดรูปแบบใช้กฎแทน

ตั้ง PCB_MODEL_URL เป็นที่อยู่ของเซิร์ฟเวอร์โมเดลแบบ OpenAI เช่น http://127.0.0.1:8092/v1
"""
import json
import re
import logging
import os
import urllib.request

from .currents import reconcile
from .keywords import keyword_rule
from .circuits import Found
from .llm_format import (BATCH, CIRCUIT_BATCH, circuit_messages, current_messages, nets_messages, parse_circuits, parse_currents,
                         parse_roles, summary_is_safe, summary_messages, write_summary)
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


UNCONNECTED = re.compile(r'^unconnected[-_(]', re.I)
SURE_GROUND = re.compile(r'^[ADPS]?GND', re.I)  # KiCad ตั้งชื่อนี้ให้ขาที่ไม่ได้ต่ออะไร


def net_roles(nets):
    """nets: [(ชื่อ, [(ref, ขา, value)])] คืน ([role], จำนวนเส้นที่โมเดลเป็นคนตอบ)
    เส้น unconnected ของ KiCad ไม่ถามโมเดล (เคยตอบว่า "unconnected" แล้วทำให้ทิ้งคำตอบทั้งชุด)"""
    asked = [n for n in nets if not UNCONNECTED.match(n[0])]
    roles, by_model, alive = {}, 0, True
    for i in range(0, len(asked), BATCH):
        part = asked[i:i + BATCH]
        text = ask(nets_messages(part)) if alive else None
        alive = text is not None  # เรียกไม่ติดครั้งเดียวก็เลิก ไม่ให้ผู้ใช้รอทีละรอบ
        got = (parse_roles(text, len(part), partial=True) if text else None) or [None] * len(part)
        by_model += sum(r is not None for r in got)
        for (name, _), role in zip(part, got):
            # ชื่อขึ้นต้นด้วย GND (เช่น GNDREF ของ KiCad) เป็นกราวด์แน่นอน ไม่เชื่อโมเดลถ้าตอบอย่างอื่น
            roles[name] = 'ground' if SURE_GROUND.match(name) else role or keyword_rule(name)
    return [roles.get(name, 'signal') for name, _ in nets], by_model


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


def guess_circuits(items, table):
    """items: จาก ic_items คืน [Found] ของ IC ที่ตารางไม่รู้จัก ตามที่โมเดลตอบ (ไม่คำนวณสูตร)
    IC ที่ตารางรู้จักไม่ถามเลย จึงไม่มีทางที่โมเดลจะขัดกับตาราง หมวด other ไม่แสดงเพราะไม่ได้บอกอะไร"""
    unknown = [item for item in items if not table.match(item[1])]
    out, alive = [], True
    for i in range(0, len(unknown), CIRCUIT_BATCH):
        part = unknown[i:i + CIRCUIT_BATCH]
        text = ask(circuit_messages(part)) if alive else None
        alive = text is not None  # เรียกไม่ติดครั้งเดียวก็เลิก
        got = parse_circuits(text, len(part)) if text else None
        for (ref, value, _), label in zip(part, got or []):
            if label and label[0] != 'other':
                out.append(Found(ref, value, label[0], label[1], by='model'))
    return out
