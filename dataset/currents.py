"""ชุดข้อมูลงาน current: เส้นไฟ + ขาอุปกรณ์ -> ขั้นกระแสและอุปกรณ์ที่ใช้ตัดสิน

เฉลยมาจากตาราง pcb_checker/parts.json ด้วยกติกา estimate() คิดจากขาที่โมเดลเห็นเท่านั้น
ชื่อรุ่นใน test_only ไม่ปรากฏใน train/val เพื่อวัดว่าโมเดลเดาอุปกรณ์ที่ไม่เคยเห็นได้ไหม
"""
import random
from collections import defaultdict

from dataset.build import SEED, group_boards, labelled, split_groups
from dataset.synth import make_board
from pcb_checker.easyeda import Pin
from pcb_checker.llm_format import BATCH, current_answer, current_messages, visible_pins
from pcb_checker.parts import PASS_THROUGH, Table, estimate

SYNTH = {'train': 600, 'val': 60, 'test': 120}
NULL_SHARE = .2


def _real_splits(boards):
    """แบ่งบอร์ดจริงแบบเดียวกับงานเดิมทุกอย่าง (rng ตั้งต้นเดียวกัน) บอร์ดจึงไม่ข้ามชุด"""
    groups = [g for g in (labelled(g) for g in group_boards(boards)) if g]
    splits = split_groups(groups, random.Random(SEED))
    by_source = {f'{b["repo"]}:{b["path"]}': b for b in boards}
    out = {}
    for name, group in splits.items():
        out[name] = [(src, [(n, [Pin(p['ref'], p['number'], p['value'], p['func']) for p in by_source[src]['nets'][n]])
                            for n, _, role in nets if role == 'power'])
                     for src, nets in group]
    return out


def _synth(rng):
    return [(name, [Pin(*p) for p in pins]) for name, pins, role in make_board(rng) if role == 'power']


def _rename(pins, table, hidden, rng, pool):
    """pool='names': แทนชื่อ test_only ด้วยชื่อที่ใช้ได้, pool='test_only': ใช้ชื่อที่ซ่อนไว้ (ถ้าตระกูลมี)"""
    out, chosen = [], {}
    for p in pins:
        part = table.match(p.value)
        is_hidden = part is not None and hidden.match(p.value) is None
        names = getattr(part, pool) if part else ()
        if names and (pool == 'test_only' or is_hidden):
            p = Pin(p.ref, p.number, chosen.setdefault(p.ref, rng.choice(names)), p.func)
        out.append(p)
    return out


def _nets_of(split, real, table, rng):
    """[(บอร์ด, source, ชื่อ, pins, pins ที่เห็น, เฉลย, unseen)] ของชุดนี้"""
    hidden = Table(table.parts, hide_test_only=True)
    boards = [(src, nets, True) for src, nets in real]
    boards += [('synthetic', _synth(rng), False) for _ in range(SYNTH[split])]
    out = []
    for i, (src, nets, is_real) in enumerate(boards):
        strip = is_real and rng.random() < .5  # ครึ่งหนึ่งไม่มีชื่อขา ให้คุ้นกับไฟล์ EasyEDA
        if split != 'test':
            pool = 'names'
        else:
            pool = 'test_only' if not is_real and i % 2 == 0 else None
        for name, pins in nets:
            pins = [Pin(p.ref, p.number, p.value, '') for p in pins] if strip else pins
            pins = _rename(pins, table, hidden, rng, pool) if pool else pins
            shown = visible_pins(pins, table)
            unseen = any(table.match(p.value) and hidden.match(p.value) is None for p in shown)
            out.append((i, src, name, pins, shown, label(pins, table, shown), unseen))
    return out



def label(pins, table, shown=None):
    """เฉลยของเส้นจากขาที่โมเดลเห็น ถ้าขาที่ซ่อนอยู่มีอุปกรณ์ที่ไม่รู้จัก ถือว่ารู้โหลดไม่ครบ"""
    shown = visible_pins(pins, table) if shown is None else shown
    seen = {(p.ref, p.number) for p in shown}
    hidden = [p for p in pins if (p.ref, p.number) not in seen]
    complete = not any(table.match(p.value) is None and not PASS_THROUGH.match(p.ref) for p in hidden)
    return estimate(shown, table, complete=complete)


def _keep_share(nets, rng):
    known = [n for n in nets if n[5] is not None]
    nulls = [n for n in nets if n[5] is None]
    keep = {id(n) for n in rng.sample(nulls, min(len(nulls), round(NULL_SHARE / (1 - NULL_SHARE) * len(known))))}
    return [n for n in nets if n[5] is not None or id(n) in keep]


def _rows(nets, table, rng, vary):
    boards = defaultdict(list)
    for n in nets:
        boards[n[0]].append(n)
    rows = []
    for group in boards.values():
        i = 0
        while i < len(group):
            part = group[i:i + (rng.randint(4, BATCH) if vary else BATCH)]
            i += len(part)
            rows.append({'task': 'current', 'source': part[0][1], 'names': [n[2] for n in part],
                         'want': [None if n[5] is None else {'amps': n[5].amps, 'by': list(n[5].by)} for n in part],
                         'unseen': [n[6] for n in part],
                         'pins': [[[p.ref, p.number, p.value, p.func] for p in n[4]] for n in part],
                         'messages': current_messages([(n[2], n[3]) for n in part], table) +
                         [{'role': 'assistant', 'content': current_answer([n[5] for n in part])}]})
    return rows


def current_rows(boards, rng, table):
    """คืน {'train', 'val', 'test'}: [แถว]"""
    real = _real_splits(boards)
    out = {}
    for split in ('train', 'val', 'test'):
        nets = _keep_share(_nets_of(split, real.get(split, []), table, rng), rng)
        out[split] = _rows(nets, table, rng, split == 'train')
        rng.shuffle(out[split])
    return out
