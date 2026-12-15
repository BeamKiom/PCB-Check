"""รันกฎตรวจการต่อวงจรกับบอร์ดจริงทุกบอร์ด เพื่อไล่ดูการเตือนผิดด้วยตา

  python -m tools.wiring_review       เขียน results/wiring_review.md
"""
import gzip
import json
from collections import Counter
from pathlib import Path

from dataset.labels import keyword_rule, label
from pcb_checker.easyeda import Pin
from pcb_checker.parts import Table
from pcb_checker.wiring import check_wiring

ROOT = Path(__file__).resolve().parent.parent


def main():
    boards = json.loads(gzip.open(ROOT / 'data' / 'boards.json.gz', 'rt', encoding='utf-8').read())
    table, rows, skipped, kinds = Table.load(), [], Counter(), Counter()
    for b in boards:
        nets = {n: [Pin(p['ref'], p['number'], p['value'], p['func']) for p in pins] for n, pins in b['nets'].items()}
        roles = {n: label(n, pins) or keyword_rule(n) for n, pins in b['nets'].items()}
        advice, skip = check_wiring(nets, roles, table, {}, off=())
        refs = {p.ref: table.match(p.value) for pins in nets.values() for p in pins}
        kinds.update(part.kind for part in refs.values() if part and part.kind in ('regulator', 'led', 'polar_cap'))
        name = f'{b["repo"]}/{b["path"]}'
        rows += [(a.rule, name, ', '.join(a.refs), a.text) for a in advice]
        skipped.update(s.split(':')[0].split(' ')[0] for s in skip)
    count = Counter(r[0] for r in rows)
    lines = [f'# ผลกฎตรวจการต่อวงจรกับบอร์ดจริง {len(boards)} บอร์ด', '',
             'จำนวนคำเตือนต่อกฎ: ' + (', '.join(f'{k} {v}' for k, v in sorted(count.items())) or 'ไม่มี'),
             'อุปกรณ์ที่เข้ากฎ: ' + ', '.join(f'{k} {v} ตัว' for k, v in sorted(kinds.items())),
             f'ข้ามเพราะไม่รู้หน้าที่ขา: {sum(skipped.values())} ครั้ง',
             'samples/ ไม่มีไฟล์ออกแบบ (มีแต่ Gerber) จึงไม่ได้รันกับ samples', '',
             '| กฎ | บอร์ด | ref | ข้อความ | เตือนถูกไหม |', '|---|---|---|---|---|']
    lines += [f'| {r} | {b} | {ref} | {t} | |' for r, b, ref, t in sorted(rows)]
    out = ROOT / 'results' / 'wiring_review.md'
    out.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print('\n'.join(lines[:6]))
    print(f'เขียน {out.relative_to(ROOT)} ({len(rows)} คำเตือน)')


if __name__ == '__main__':
    main()
