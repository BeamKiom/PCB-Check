"""คะแนนงานออกแบบแบบนับประโยคซ้ำครั้งเดียว: python -m tools.distinct_design fewshot-design qwen5-after-design

data/test_design.jsonl มี 200 ประโยค แต่บางประโยคต่างกันแค่ช่องว่างหรือตัวพิมพ์ คะแนนจาก 200 จึงให้น้ำหนักประโยคซ้ำมากไป"""
import json
import sys
from collections import defaultdict

from train.evaluate import ROOT, design_scores, load, parse_design


def distinct_exact(rows, texts):
    """คืน (จำนวนประโยคไม่ซ้ำ, สัดส่วนที่ถูกทั้งก้อน) ประโยคซ้ำที่ตอบไม่เหมือนกันใช้ค่าเฉลี่ย"""
    groups = defaultdict(list)
    for row, text in zip(rows, texts):
        groups[''.join(row['text'].split()).lower()].append(design_scores([row], [parse_design(text)])['exact'])
    return len(groups), sum(sum(g) / len(g) for g in groups.values()) / max(1, len(groups))


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    rows = load(ROOT / 'data' / 'test_design.jsonl')
    for name in sys.argv[1:]:
        saved = json.loads((ROOT / 'results' / f'{name}.json').read_text(encoding='utf-8'))
        n, exact = distinct_exact(rows, saved['answers'])
        print(f'{name}: ไม่ซ้ำ {n} ประโยค ถูกทั้งก้อน {exact:.1%}')
