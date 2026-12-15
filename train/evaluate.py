"""วัดผลบน data/test.jsonl (หรือ --data data/test_current.jsonl สำหรับงานเดากระแส)

  python -m train.evaluate --keyword                                   กฎจับคำ (ไม่ใช้ GPU)
  python -m train.evaluate --table --data data/test_current.jsonl --name table-current   ตารางอย่างเดียว (ไม่ใช้ GPU)
  python -m train.evaluate --model Qwen/Qwen3-1.7B --name before       โมเดลก่อนเทรน
  python -m train.evaluate --model Qwen/Qwen3-1.7B --adapter out/lora --name after
ผลเก็บที่ results/<name>.json
"""
import argparse
import json
from collections import Counter
from pathlib import Path

from dataset.labels import keyword_rule
from pcb_checker.easyeda import Pin
from pcb_checker.llm_format import ROLES, current_answer, parse_currents, parse_roles, summary_is_safe
from pcb_checker.parts import LEVELS, Table, estimate

ROOT = Path(__file__).resolve().parent.parent


def load(path):
    return [json.loads(s) for s in Path(path).read_text(encoding='utf-8').splitlines()]


def net_scores(rows, answers):
    """answers: [role ครบทุกเส้น หรือ None] คำตอบที่ผิดรูปแบบนับว่าผิดทุกเส้นในข้อนั้น"""
    table = Counter()
    for row, got in zip(rows, answers):
        for want, role in zip(row['roles'], got or ['invalid'] * len(row['roles'])):
            table[want, role] += 1
    total = sum(table.values())
    out = {'nets': total, 'valid_json': sum(a is not None for a in answers) / max(1, len(rows)),
           'accuracy': sum(table[r, r] for r in ROLES) / max(1, total), 'per_role': {}}
    for r in ROLES:
        said, true = sum(table[w, r] for w in ROLES), sum(n for (w, _), n in table.items() if w == r)
        p, c = table[r, r] / said if said else 0, table[r, r] / true if true else 0
        out['per_role'][r] = {'precision': p, 'recall': c, 'f1': 2 * p * c / (p + c) if p + c else 0, 'count': true}
    out['macro_f1'] = sum(v['f1'] for v in out['per_role'].values()) / len(ROLES)
    out['confusion'] = {w: {g: table[w, g] for g in (*ROLES, 'invalid')} for w in ROLES}
    return out


def score(rows, texts):
    """texts: คำตอบดิบของโมเดล เรียงตรงกับ rows"""
    out, pairs = {}, list(zip(rows, texts))
    for variant in ('named', 'auto'):
        mine = [(r, t) for r, t in pairs if r['task'] == 'nets' and r['variant'] == variant]
        out[variant] = net_scores([r for r, _ in mine], [parse_roles(t, len(r['roles'])) for r, t in mine])
    mine = [(r, t) for r, t in pairs if r['task'] == 'summary']
    out['summary_safe'] = sum(summary_is_safe(t, r['facts']) for r, t in mine) / len(mine) if mine else None
    return out


def _level(amps):
    return LEVELS.index(amps) if amps is not None else None


def _current_part(nets):
    """nets: [(want, got, pins)] got = 'invalid' เมื่อคำตอบทั้งข้อผิดรูปแบบ"""
    answered = [(w, g, p) for w, g, p in nets if g != 'invalid']
    both = [(w, g) for w, g, _ in answered if w is not None and g is not None]
    said_null = [w for w, g, _ in answered if g is None]
    want_null = [g for w, g, _ in nets if w is None]
    with_by = [(g, p) for _, g, p in answered if g is not None]
    amps = lambda x: None if x is None else x['amps']  # noqa: E731
    near = [g != 'invalid' and (amps(w) is None) == (amps(g) is None) and
            (amps(w) is None or abs(_level(amps(w)) - _level(amps(g))) <= 1) for w, g, _ in nets]
    n = len(nets)
    return {'nets': n,
            'exact': sum(g != 'invalid' and amps(w) == amps(g) for w, g, _ in nets) / max(1, n),
            'within_one': sum(near) / max(1, n),
            'under': sum(g['amps'] < w['amps'] for w, g in both) / max(1, len(both)),
            'null_precision': sum(w is None for w in said_null) / max(1, len(said_null)),
            'null_recall': sum(g is None for g in want_null) / max(1, len(want_null)),
            'by_on_net': sum(set(g['by']) <= {q[0] for q in p} for g, p in with_by) / max(1, len(with_by))}


def current_scores(rows, answers):
    """answers: [ต่อข้อ: [{'amps', 'by'} หรือ None ต่อเส้น] หรือ None ถ้าทั้งข้อผิดรูปแบบ]"""
    nets = []
    for row, got in zip(rows, answers):
        got = got or ['invalid'] * len(row['want'])
        nets += [(w, g, p, u) for w, g, p, u in zip(row['want'], got, row['pins'], row['unseen'])]
    out = {'valid_json': sum(a is not None for a in answers) / max(1, len(rows)),
           **_current_part([n[:3] for n in nets])}
    out['seen'] = _current_part([n[:3] for n in nets if not n[3]])
    out['unseen'] = _current_part([n[:3] for n in nets if n[3]])
    return out


def table_answers(rows):
    """ตัวเทียบ: ตารางที่ซ่อนรุ่น test_only ดูขาชุดเดียวกับที่โมเดลเห็น"""
    table = Table.load(hide_test_only=True)
    return [current_answer([estimate([Pin(*q) for q in pins], table) for pins in r['pins']]) for r in rows]


def keyword_answers(rows):
    return [json.dumps({str(i): keyword_rule(n) for i, n in enumerate(r['names'], 1)}) if r['task'] == 'nets' else ''
            for r in rows]


def model_answers(rows, model_id, adapter, batch):
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer
    tok = AutoTokenizer.from_pretrained(model_id, padding_side='left')
    model = AutoModelForCausalLM.from_pretrained(model_id, dtype=torch.bfloat16 if torch.cuda.is_available() else torch.float32,
                                                 device_map='auto' if torch.cuda.is_available() else None)
    if adapter:
        from peft import PeftModel
        model = PeftModel.from_pretrained(model, adapter)
    model.eval()
    out = []
    for i in range(0, len(rows), batch):
        prompts = [tok.apply_chat_template(r['messages'][:2], tokenize=False, add_generation_prompt=True, enable_thinking=False)
                   for r in rows[i:i + batch]]
        x = tok(prompts, return_tensors='pt', padding=True, add_special_tokens=False).to(model.device)
        with torch.no_grad():
            y = model.generate(**x, max_new_tokens=512, do_sample=False)
        out += tok.batch_decode(y[:, x['input_ids'].shape[1]:], skip_special_tokens=True)
        print(f'{len(out)}/{len(rows)}', flush=True)
    return out


def show_current(r):
    print(f'\nเดากระแส: {r["nets"]} เส้น  ตรงขั้น {r["exact"]:.1%}  ห่าง ≤1 ขั้น {r["within_one"]:.1%}  '
          f'ตอบต่ำเกิน {r["under"]:.1%}  JSON ถูกรูปแบบ {r["valid_json"]:.0%}')
    print(f'  ตอบ null: precision {r["null_precision"]:.0%}  recall {r["null_recall"]:.0%}   by อยู่บนเส้น {r["by_on_net"]:.0%}')
    for k, title in (('seen', 'รุ่นที่เคยเห็น'), ('unseen', 'รุ่นที่ไม่เคยเห็น')):
        v = r[k]
        print(f'  {title}: {v["nets"]} เส้น  ตรงขั้น {v["exact"]:.1%}  ห่าง ≤1 ขั้น {v["within_one"]:.1%}')


def show(result):
    for v, title in (('named', 'ชื่อเส้นจริง'), ('auto', 'ชื่ออัตโนมัติ/ไม่มีชื่อ')):
        r = result[v]
        print(f'\n{title}: {r["nets"]} เส้น  ถูก {r["accuracy"]:.1%}  macro-F1 {r["macro_f1"]:.3f}  JSON ถูกรูปแบบ {r["valid_json"]:.0%}')
        print('  เฉลย \\ ตอบ' + ''.join(f'{g:>9}' for g in (*ROLES, 'invalid')))
        for w in ROLES:
            print(f'  {w:<11}' + ''.join(f'{n:>9}' for n in r['confusion'][w].values()) + f'   recall {r["per_role"][w]["recall"]:.0%}')
    if result['summary_safe'] is not None:
        print(f'\nข้อความสรุปที่ตัวเลขและเส้นถูกครบ: {result["summary_safe"]:.0%}')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--keyword', action='store_true')
    ap.add_argument('--table', action='store_true', help='ตัวเทียบตารางอย่างเดียว สำหรับงานเดากระแส')
    ap.add_argument('--model')
    ap.add_argument('--adapter')
    ap.add_argument('--name')
    ap.add_argument('--batch', type=int, default=8)
    ap.add_argument('--limit', type=int, help='ใช้แค่กี่ข้อแรก สำหรับลองว่ารันได้')
    ap.add_argument('--data', default=ROOT / 'data' / 'test.jsonl')
    args = ap.parse_args()
    if args.keyword + args.table + bool(args.model) != 1:
        ap.error('เลือก --keyword, --table หรือ --model อย่างใดอย่างหนึ่ง')
    rows = load(args.data)[:args.limit]
    current = bool(rows) and rows[0]['task'] == 'current'
    if current == args.keyword or (args.table and not current):
        ap.error('--keyword ใช้กับ test.jsonl, --table ใช้กับ test_current.jsonl')
    texts = (keyword_answers(rows) if args.keyword else table_answers(rows) if args.table
             else model_answers(rows, args.model, args.adapter, args.batch))
    if current:
        result = current_scores(rows, [parse_currents(t, len(r['want'])) for r, t in zip(rows, texts)])
        show_current(result)
    else:
        result = score(rows, texts)
        if args.keyword:
            result['summary_safe'] = None  # กฎจับคำไม่ได้ทำงานสรุป
        show(result)
    name = args.name or ('keyword' if args.keyword else 'table-current' if args.table else 'model')
    out = ROOT / 'results' / f'{name}.json'
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({'args': {k: str(v) for k, v in vars(args).items() if k != 'data'}, **result,
                               **({} if args.keyword or args.table else {'answers': texts})}, ensure_ascii=False, indent=1), encoding='utf-8')
    print(f'\nเก็บผลที่ results/{name}.json')


if __name__ == '__main__':
    main()
