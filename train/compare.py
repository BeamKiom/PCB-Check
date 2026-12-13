"""รวมผลใน results/ เป็นตารางเดียว: python -m train.compare keyword qwen-before qwen-after"""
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


def main():
    results = {n: json.loads((RESULTS / f'{n}.json').read_text(encoding='utf-8')) for n in sys.argv[1:]}
    text = table(results)
    print(text)
    (RESULTS / 'compare.md').write_text(text + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
