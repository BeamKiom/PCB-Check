"""วัดผลบน data/test.jsonl

  python -m train.evaluate --keyword                                   กฎจับคำ (ไม่ใช้ GPU)
  python -m train.evaluate --model Qwen/Qwen3-1.7B --name before       โมเดลก่อนเทรน
  python -m train.evaluate --model Qwen/Qwen3-1.7B --adapter out/lora --name after
ผลเก็บที่ results/<name>.json
"""
import argparse
import json
from collections import Counter
from pathlib import Path

from dataset.labels import keyword_rule
from pcb_checker.llm_format import ROLES, parse_roles, summary_is_safe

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
    ap.add_argument('--model')
    ap.add_argument('--adapter')
    ap.add_argument('--name')
    ap.add_argument('--batch', type=int, default=8)
    ap.add_argument('--limit', type=int, help='ใช้แค่กี่ข้อแรก สำหรับลองว่ารันได้')
    ap.add_argument('--data', default=ROOT / 'data' / 'test.jsonl')
    args = ap.parse_args()
    if args.keyword == bool(args.model):
        ap.error('เลือก --keyword หรือ --model อย่างใดอย่างหนึ่ง')
    rows = load(args.data)[:args.limit]
    texts = keyword_answers(rows) if args.keyword else model_answers(rows, args.model, args.adapter, args.batch)
    result = score(rows, texts)
    if args.keyword:
        result['summary_safe'] = None  # กฎจับคำไม่ได้ทำงานสรุป
    show(result)
    name = args.name or ('keyword' if args.keyword else 'model')
    out = ROOT / 'results' / f'{name}.json'
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({'args': {k: str(v) for k, v in vars(args).items() if k != 'data'}, **result,
                               **({} if args.keyword else {'answers': texts})}, ensure_ascii=False, indent=1), encoding='utf-8')
    print(f'\nเก็บผลที่ results/{name}.json')


if __name__ == '__main__':
    main()
