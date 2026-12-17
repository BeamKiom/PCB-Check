"""รวมชุดข้อมูลเป็น data/{train,val,test}.jsonl

ใช้: python -m dataset.build        (ไม่ยอมเขียนทับ test เดิม เว้นแต่ใส่ --new-test)
"""
import argparse
import gzip
import json
import random
import re
from collections import Counter, defaultdict
from pathlib import Path

from dataset.labels import label
from dataset.summaries import make_summary
from dataset.synth import make_board
from pcb_checker.llm_format import BATCH, nets_answer, nets_messages, summary_messages

DATA = Path(__file__).resolve().parent.parent / 'data'
SEED = 2026
# รอบ 2 (16 ธ.ค.) งานเดิมตกเกิน 2 จุดหลังเพิ่มงาน circuit จึงเพิ่มน้ำหนักงานกระแสและลดงาน circuit ใน train
CURRENT_REPEAT = 2
CIRCUIT_SHARE = .5
# รอบ 3 เส้นไม่มีชื่อยังตก จึงเพิ่มตัวอย่างชื่ออัตโนมัติจากบอร์ดจริงของ train อีก AUTO_REPEAT รอบ (rng แยก test ไม่เปลี่ยน)
AUTO_REPEAT = 0  # โมเดลที่ใช้จริง (qwen3) เทรนด้วย 0 รอบ qwen4 ลอง 4 แล้วไม่ดีขึ้น
DESIGN_TRAIN, DESIGN_VAL, DESIGN_TEST = 1200, 150, 200  # งานออกแบบวงจรจากประโยค (เอกสารออกแบบ 17 ธ.ค. ข้อ 6)


def load_boards():
    return json.loads(gzip.decompress((DATA / 'boards.json.gz').read_bytes()))


def _traits(board):
    return {(n, len(p)) for n, p in board['nets'].items() if len(p) > 1}


def _overlap(a, b):
    return len(a & b) / max(1, min(len(a), len(b)))


def group_boards(boards):
    """บอร์ดของเจ้าของเดียวกัน หรือที่หน้าตาซ้ำกัน ถือเป็นกลุ่มเดียว จะได้ไม่หลุดข้ามชุด"""
    parent = list(range(len(boards)))

    def root(i):
        while parent[i] != i:
            i = parent[i]
        return i

    sets = [_traits(b) for b in boards]
    for i, a in enumerate(boards):
        for j in range(i):
            if a['repo'].split('/')[0] == boards[j]['repo'].split('/')[0] or _overlap(sets[i], sets[j]) > .4:
                parent[root(i)] = root(j)
    groups = defaultdict(list)
    for i, b in enumerate(boards):
        groups[root(i)].append(b)
    return list(groups.values())


REVIEW = {(r['repo'], r['name']): r['role'] for r in
          json.loads(Path(__file__).with_name('review.json').read_text(encoding='utf-8'))}


def labelled(group):
    """เส้นที่มีเฉลย แยกตามบอร์ด ตัดบอร์ดรุ่นซ้ำและเส้นซ้ำในกลุ่ม"""
    seen, out, kept = set(), [], []
    for b in sorted(group, key=lambda b: -len(b['nets'])):
        if any(_overlap(_traits(b), k) > .4 for k in kept):
            continue  # รุ่นแก้ไขของบอร์ดเดียวกัน
        kept.append(_traits(b))
        nets = []
        for name, pins in b['nets'].items():
            role = REVIEW.get((b['repo'], name), label(name, pins))
            # ตัดเลข ref ออกก่อนเทียบ วงจรช่องซ้ำ ๆ จะได้นับครั้งเดียว
            key = (re.sub(r'\d+', '#', name), role, tuple(sorted({(p['value'], p['number']) for p in pins})))
            if role and key not in seen:
                seen.add(key)
                nets.append((name, [(p['ref'], p['number'], p['value']) for p in pins], role))
        if nets:
            out.append((f'{b["repo"]}:{b["path"]}', nets))
    return out


def _signal_cap(nets):
    return max(8, 2 * sum(r != 'signal' for *_, r in nets))


def balanced(nets, rng):
    """สุ่มสัญญาณมาไม่เกินโควตา ไม่ให้ท่วมเส้นไฟ"""
    signal = [n for n in nets if n[2] == 'signal']
    out = [n for n in nets if n[2] != 'signal'] + rng.sample(signal, min(len(signal), _signal_cap(nets)))
    rng.shuffle(out)
    return out


def hide_names(nets, rng):
    """ชื่ออัตโนมัติแบบ EasyEDA หรือไม่มีชื่อเลย"""
    style = rng.choice(['N$', '$1N', 'pin', None])
    out = []
    for i, (_, pins, role) in enumerate(nets):
        ref, number, _ = rng.choice(pins)
        name = None if style is None else f'{ref}_{number}' if style == 'pin' else f'{style}{i * 3 + rng.randint(1, 3)}'
        out.append((name, pins, role))
    return out


def net_rows(source, nets, variant, rng, vary=True):
    rows, i = [], 0
    while i < len(nets):
        part = nets[i:i + (rng.randint(4, BATCH) if vary else BATCH)]
        i += len(part)
        messages = nets_messages([(n, p) for n, p, _ in part])
        roles = [r for *_, r in part]
        rows.append({'task': 'nets', 'variant': variant, 'source': source, 'names': [n for n, *_ in part], 'roles': roles,
                     'messages': messages + [{'role': 'assistant', 'content': nets_answer(roles)}]})
    return rows


def board_rows(source, nets, rng, vary=True):
    nets = balanced(nets, rng)
    return net_rows(source, nets, 'named', rng, vary) + net_rows(source, hide_names(nets, rng), 'auto', rng, vary)


def auto_rows(groups, repeats, rng):
    """ตัวอย่างเพิ่มเฉพาะแบบชื่ออัตโนมัติ สุ่มสัญญาณ การจัดกลุ่ม และชื่อใหม่ทุกรอบ"""
    return [row for _ in range(repeats) for src, nets in groups
            for row in net_rows(src, hide_names(balanced(nets, rng), rng), 'auto', rng)]


def summary_rows(count, rng):
    rows = []
    for _ in range(count):
        found, text = make_summary(rng)
        rows.append({'task': 'summary', 'variant': 'synthetic', 'source': 'synthetic', 'facts': found,
                     'messages': summary_messages(found) + [{'role': 'assistant', 'content': text}]})
    return rows


# เจ้าของบอร์ดที่เป็นชุด test ตรึงไว้ก่อนวัดผลครั้งแรก เฉลยทุกเส้นผ่านการตรวจแล้ว ห้ามเปลี่ยน
TEST_OWNERS = {
    '0xSufi', 'Jana-Marie', 'OpenDrone-hw', 'OpenLightingProject', 'Pakequis', 'atonizzo', 'brainsmoke', 'duckyb',
    'eliassjogreen', 'galopago', 'justbuchanan', 'justsem', 'karmakrafts', 'portlandhodl', 'seunghyukchoe',
    'solar-cooker-UHasselt', 'tushroy', 'zhiayang'}


def split_groups(groups, rng):
    """test ตามรายชื่อที่ตรึงไว้ ที่เหลือสุ่มเป็น val ราว 10% ของเส้น"""
    sized = [(g, sum(min(len(n), _signal_cap(n) * 3 // 2) for _, n in g)) for g in groups]
    total = sum(s for _, s in sized)
    rng.shuffle(sized)
    out, got = defaultdict(list), Counter()
    for g, size in sized:
        if any(src.split('/')[0] in TEST_OWNERS for src, _ in g):
            name = 'test'
        else:
            name = 'val' if got['val'] < .10 * total and got['val'] + size < .15 * total else 'train'
        out[name] += g
        got[name] += size
    return out


def build(boards, synth=300, summaries=450, auto_repeat=0):
    rng = random.Random(SEED)
    groups = [g for g in (labelled(g) for g in group_boards(boards)) if g]
    splits = split_groups(groups, rng)
    # train ใช้บอร์ดจริงซ้ำ 4 รอบ แต่ละรอบสุ่มสัญญาณ การจัดกลุ่ม และชื่ออัตโนมัติใหม่
    out = {k: [row for _ in range(4 if k == 'train' else 1) for src, nets in splits[k]
               for row in board_rows(src, nets, rng, k == 'train')] for k in ('train', 'val', 'test')}
    for k, boards_n, sums in (('train', synth, summaries), ('val', synth // 10, summaries // 9), ('test', 0, 100)):
        for i in range(boards_n):
            nets = make_board(rng)
            rng.shuffle(nets)
            out[k] += (net_rows('synthetic', nets, 'named', rng) if i % 2 else
                       net_rows('synthetic', hide_names(nets, rng), 'auto', rng))
        out[k] += summary_rows(sums, rng)
    out['train'] += auto_rows(splits['train'], auto_repeat, random.Random(SEED + 5))
    rng.shuffle(out['train'])
    return out


def mix(old, current, circuit, rng, current_repeat=1, circuit_share=1.0):
    """รวมงานเดิม + กระแส (ซ้ำ current_repeat รอบ) + circuit (สุ่มเก็บ circuit_share ส่วน) แล้วสับ"""
    keep = rng.sample(circuit, round(len(circuit) * circuit_share))
    rows = old + current * current_repeat + keep
    rng.shuffle(rows)
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--new-test', action='store_true', help='เขียนทับ test เดิม (ผลที่เคยวัดจะเทียบกันไม่ได้)')
    args = ap.parse_args()
    from dataset.currents import current_rows
    from pcb_checker.parts import Table
    boards = load_boards()
    out = build(boards, auto_repeat=AUTO_REPEAT)
    current = current_rows(boards, random.Random(SEED + 1), Table.load())
    from dataset.circuits import Labels, circuit_rows, write_review
    circuit = circuit_rows(boards, random.Random(SEED + 3), Labels.load())  # rng แยก ข้อมูลงานเดิมจึงไม่เปลี่ยน
    out['train'] = mix(out['train'], current['train'], circuit['train'], random.Random(SEED + 2),
                       CURRENT_REPEAT, CIRCUIT_SHARE)
    out['val'] = mix(out['val'], current['val'], circuit['val'], random.Random(SEED + 2))
    out['test_current'] = current['test']
    out['test_circuit'] = circuit['test']
    # งานออกแบบ (รุ่น 3): rng แยก SEED + 4 ข้อมูลงานเดิมและ test เดิมจึงไม่เปลี่ยน
    from dataset.synth_design import design_rows, human_rows
    design_rng = random.Random(SEED + 4)
    for k, n in (('train', DESIGN_TRAIN), ('val', DESIGN_VAL)):
        out[k] = out[k] + design_rows(design_rng, n, k)
        design_rng.shuffle(out[k])
    out['test_design'] = design_rows(design_rng, DESIGN_TEST, 'test')
    out['test_design_human'] = human_rows()
    (DATA / 'design_human.txt').write_text(''.join(r['text'] + '\n' for r in out['test_design_human']),
                                           encoding='utf-8', newline='\n')
    review = DATA / 'test_circuit_review.csv'
    if not review.exists():  # ไม่เขียนทับไฟล์ที่ผู้ใช้อาจกำลังตรวจอยู่
        write_review(circuit['test'], review)
    for name, rows in out.items():
        path = DATA / f'{name}.jsonl'
        text = ''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in rows)
        if name.startswith('test') and path.exists() and not args.new_test and path.read_text(encoding='utf-8') != text:
            raise SystemExit('test จะเปลี่ยนไปจากเดิม ถ้าตั้งใจให้ใส่ --new-test')
        path.write_text(text, encoding='utf-8', newline='\n')
        roles = Counter(x for r in rows if r['task'] == 'nets' for x in r['roles'])
        real = {r['source'] for r in rows} - {'synthetic'}
        print(name, len(rows), 'ตัวอย่าง', dict(Counter(r['task'] for r in rows)), dict(roles), f'บอร์ดจริง {len(real)}')


if __name__ == '__main__':
    main()
