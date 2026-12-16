"""ชุดข้อมูลงาน circuit: IC + สิ่งที่ต่อกับแต่ละขา -> หมวดวงจรและชื่อภาษาไทย (spec หัวข้อ 5)

ป้ายมาจาก dataset/circuit_labels.json ชื่อรุ่นใน test_only ไม่ปรากฏใน train/val
บอร์ดจริงแบ่งชุดแบบเดียวกับงานเดิม (rng ตั้งต้นเดียวกัน) บอร์ดสังเคราะห์สุ่มชื่อรุ่นใหม่ตามชุด
"""
import csv
import json
import random
import re
from pathlib import Path

from dataset.build import SEED, group_boards, labelled, split_groups
from dataset.synth_circuits import make_circuit_board
from pcb_checker.easyeda import Pin
from pcb_checker.keywords import keyword_rule
from pcb_checker.llm_format import CIRCUIT_BATCH, circuit_answer, circuit_messages, ic_items
from pcb_checker.parts import _clean

SYNTH = {'train': 420, 'val': 42, 'test': 66}
UNSEEN_SHARE = .5
MAX_CHARS = 2200     # คำถามยาวกว่านี้ (บอร์ดที่มีบัสข้อมูลเยอะ) แบ่งเป็นข้อย่อย ให้ไม่เกิน 2048 token   # ใน test ใช้ชื่อรุ่นที่ซ่อนไว้ราวครึ่งหนึ่งของ IC ที่ตระกูลมีชื่อซ่อน


class Labels:
    def __init__(self, entries):
        self.entries = entries
        self._re = [(e, re.compile(e['pattern'])) for e in entries]
        self.hidden = tuple(_clean(n) for e in entries for n in e['test_only'])

    @classmethod
    def load(cls, path=Path(__file__).with_name('circuit_labels.json')):
        return cls(json.loads(Path(path).read_text(encoding='utf-8'))['labels'])

    def match(self, value):
        text = _clean(value)
        if not text or text == '~':
            return None
        # ชื่อจาก KiCad มักมียี่ห้อหรือตัวถังต่อด้วย _ เช่น MaxLinear_XR22417-48, NCP1117-3.3_SOT223
        for candidate in (text, *text.split(), *re.split(r'[\s_]+', text)):
            for entry, rx in self._re:
                if rx.fullmatch(candidate):
                    return entry
        return None

    def is_hidden(self, value):
        text = _clean(value)
        return any(c.startswith(self.hidden) for c in (text, *re.split(r'[\s_]+', text))) if text else False


def _real_boards(boards):
    """{'train'|'val'|'test': [(source, {ชื่อเส้น: [Pin]}, {ชื่อเส้น: role})]} แบ่งเหมือนงานเดิม"""
    groups = [g for g in (labelled(g) for g in group_boards(boards)) if g]
    splits = split_groups(groups, random.Random(SEED))
    by_source = {f'{b["repo"]}:{b["path"]}': b for b in boards}
    out = {}
    for name, group in splits.items():
        out[name] = []
        for src, nets in group:
            roles = {n: role for n, _, role in nets}
            net_pins = {n: [Pin(p['ref'], p['number'], p['value'], p['func']) for p in pins]
                        for n, pins in by_source[src]['nets'].items()}
            out[name].append((src, net_pins, {n: roles.get(n) or keyword_rule(n) for n in net_pins}))
    return out


def _rename(net_pins, labels, split, rng):
    """สุ่มชื่อรุ่นของ IC ในบอร์ดสังเคราะห์ใหม่จากตระกูลเดียวกัน test ใช้ชื่อที่ซ่อนไว้ราวครึ่งหนึ่ง"""
    chosen = {}
    for pins in net_pins.values():
        for p in pins:
            entry = labels.match(p.value) if re.match(r'^(U|IC)\d', p.ref, re.I) else None
            if entry and p.ref not in chosen:
                pool = entry['test_only'] if split == 'test' and entry['test_only'] and rng.random() < UNSEEN_SHARE else entry['names']
                chosen[p.ref] = rng.choice(pool)
    return {n: [Pin(p.ref, p.number, chosen.get(p.ref, p.value), p.func) for p in pins] for n, pins in net_pins.items()}


def _rows(source, net_pins, roles, labels, split):
    items = [it for it in ic_items(net_pins, roles) if _clean(it[1]) not in ('', '~')]
    if split != 'test':
        items = [it for it in items if not labels.is_hidden(it[1])]
    rows, parts = [], []
    for item in items:
        if parts and len(parts[-1]) < CIRCUIT_BATCH and \
                len(circuit_messages(parts[-1] + [item])[1]['content']) <= MAX_CHARS:
            parts[-1].append(item)
        else:
            parts.append([item])
    for part in parts:
        entries = [labels.match(value) for _, value, _ in part]
        answer = [(e['kind'], e['name']) if e else None for e in entries]
        rows.append({'task': 'circuit', 'source': source, 'refs': [r for r, _, _ in part],
                     'values': [v for _, v, _ in part], 'want': [e['kind'] if e else None for e in entries],
                     'seen': [not labels.is_hidden(v) for _, v, _ in part],
                     'messages': circuit_messages(part) + [{'role': 'assistant', 'content': circuit_answer(answer)}]})
    return rows


def circuit_rows(boards, rng, labels):
    """คืน {'train', 'val', 'test'}: [แถว]"""
    real = _real_boards(boards)
    out = {}
    for split in ('train', 'val', 'test'):
        rows = [r for src, nets, roles in real.get(split, []) for r in _rows(src, nets, roles, labels, split)]
        for _ in range(SYNTH[split]):
            board = make_circuit_board(rng)
            net_pins = {n: [Pin(*p) for p in pins] for n, pins, _ in board}
            roles = {n: role for n, _, role in board}
            rows += _rows('synthetic', _rename(net_pins, labels, split, rng), roles, labels, split)
        rng.shuffle(rows)
        out[split] = rows
    return out


def write_review(rows, path, count=60, seed=SEED):
    """ตัวอย่าง IC จากชุด test ให้ผู้ใช้ตรวจหมวดด้วยตา เน้นบอร์ดจริง"""
    items = [(r['source'], ref, value, want) for r in rows for ref, value, want in zip(r['refs'], r['values'], r['want'])]
    real = [i for i in items if i[0] != 'synthetic']
    synth = [i for i in items if i[0] == 'synthetic']
    pick = random.Random(seed)
    chosen = pick.sample(real, min(len(real), count * 2 // 3))
    chosen += pick.sample(synth, min(len(synth), count - len(chosen)))
    with open(path, 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.writer(f)
        w.writerow(['source', 'ref', 'ชื่อรุ่น', 'หมวดที่ติด', 'ถูกไหม (ใส่ x ถ้าผิด)', 'หมวดที่ถูก'])
        for source, ref, value, want in sorted(chosen):
            w.writerow([source, ref, value, want or 'null (ไม่รู้)', '', ''])
