"""รวมผลใน results/ เป็นตาราง: python -m train.compare keyword qwen-before qwen-after table-current qwen-after-current
ผลงานเดากระแส (มีคีย์ exact) เป็นตารางที่สอง งานบอกหมวดวงจร (มีคีย์ items) เป็นตารางที่สาม"""
import json
import sys
from pathlib import Path

RESULTS = Path(__file__).resolve().parent.parent / 'results'


def table(results):
    """results: {ชื่อ: ผลจาก train.evaluate}"""
    lines = ['| วิธี | ชื่อจริง: ถูก | ชื่อจริง: F1 | ไม่มีชื่อ: ถูก | ไม่มีชื่อ: F1 | ไม่มีชื่อ: หาเส้นไฟเจอ | JSON ถูก | สรุปถูก |',
             '|---|---|---|---|---|---|---|---|']
    for name, r in results.items():
        a, b = r['named'], r['auto']
        safe = '-' if r['summary_safe'] is None else f'{r["summary_safe"]:.0%}'
        lines.append(f'| {name} | {a["accuracy"]:.1%} | {a["macro_f1"]:.3f} | {b["accuracy"]:.1%} | {b["macro_f1"]:.3f} '
                     f'| {b["per_role"]["power"]["recall"]:.0%} | {(a["valid_json"] + b["valid_json"]) / 2:.0%} | {safe} |')
    return '\n'.join(lines)


def current_table(results):
    """results: {ชื่อ: ผลจาก current_scores}"""
    lines = ['| วิธี | ตรงขั้น | ห่าง ≤1 ขั้น | ตอบต่ำเกิน | ไม่เคยเห็น: ห่าง ≤1 ขั้น | `by` ถูก | JSON ถูก |',
             '|---|---|---|---|---|---|---|']
    for name, r in results.items():
        lines.append(f'| {name} | {r["exact"]:.1%} | {r["within_one"]:.1%} | {r["under"]:.1%} '
                     f'| {r["unseen"]["within_one"]:.1%} | {r["by_on_net"]:.0%} | {r["valid_json"]:.0%} |')
    return '\n'.join(lines)


def circuit_table(results):
    """results: {ชื่อ: ผลจาก circuit_scores}"""
    lines = ['| วิธี | หมวดถูก | เคยเห็น: ถูก | ไม่เคยเห็น: ถูก | ตอบ "ไม่รู้" ถูก (precision) | หา "ไม่รู้" เจอ (recall) | JSON ถูก |',
             '|---|---|---|---|---|---|---|']
    for name, r in results.items():
        lines.append(f'| {name} | {r["accuracy"]:.1%} | {r["seen"]["accuracy"]:.1%} | {r["unseen"]["accuracy"]:.1%} '
                     f'| {r["null_precision"]:.0%} | {r["null_recall"]:.0%} | {r["valid_json"]:.0%} |')
    return '\n'.join(lines)


def main():
    results = {n: json.loads((RESULTS / f'{n}.json').read_text(encoding='utf-8')) for n in sys.argv[1:]}
    nets = {n: r for n, r in results.items() if 'exact' not in r and 'items' not in r}
    amps = {n: r for n, r in results.items() if 'exact' in r}
    kinds = {n: r for n, r in results.items() if 'items' in r}
    text = '\n\n'.join(t for t in (nets and table(nets), amps and current_table(amps), kinds and circuit_table(kinds)) if t)
    print(text)
    (RESULTS / 'compare.md').write_text(text + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
