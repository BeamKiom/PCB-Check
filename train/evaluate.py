"""วัดผลบน data/test.jsonl (หรือ --data data/test_current.jsonl สำหรับงานเดากระแส)

  python -m train.evaluate --keyword                                   กฎจับคำ (ไม่ใช้ GPU)
  python -m train.evaluate --table --data data/test_current.jsonl --name table-current   ตารางอย่างเดียว (ไม่ใช้ GPU)
  python -m train.evaluate --model Qwen/Qwen3-1.7B --name before       โมเดลก่อนเทรน
  python -m train.evaluate --model Qwen/Qwen3-1.7B --adapter out/lora --name after
  python -m train.evaluate --rules --data data/test_design.jsonl --name rules-design   กฎจับคำงานออกแบบ (ไม่ใช้ GPU)
  python -m train.evaluate --model Qwen/Qwen3-1.7B --shots 3 --name fewshot            โมเดลก่อนเทรน + ตัวอย่างใน prompt
ผลเก็บที่ results/<name>.json
"""
import argparse
import json
import random
from collections import Counter
from pathlib import Path

from dataset.labels import keyword_rule
from pcb_checker.easyeda import Pin
from pcb_checker.circuits import CircuitTable
from pcb_checker.llm_format import (ROLES, circuit_answer, current_answer, design_answer, parse_circuits, parse_currents,
                                    parse_design, parse_roles, summary_is_safe)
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


def _circuit_part(items):
    """items: [(want, got)] got = 'invalid' เมื่อคำตอบทั้งข้อผิดรูปแบบ"""
    return {'items': len(items), 'accuracy': sum(g != 'invalid' and g == w for w, g in items) / max(1, len(items))}


def circuit_scores(rows, answers):
    """answers: [ต่อข้อ: [(kind, name) หรือ None ต่อ IC] หรือ None ถ้าทั้งข้อผิดรูปแบบ]"""
    items = []
    for row, got in zip(rows, answers):
        kinds = [g[0] if g else None for g in got] if got else ['invalid'] * len(row['want'])
        items += list(zip(row['want'], kinds, row['seen']))
    said_null = [w for w, g, _ in items if g is None]
    want_null = [g for w, g, _ in items if w is None]
    return {'valid_json': sum(a is not None for a in answers) / max(1, len(rows)),
            **_circuit_part([(w, g) for w, g, _ in items]),
            'null_precision': sum(w is None for w in said_null) / max(1, len(said_null)),
            'null_recall': sum(g is None for g in want_null) / max(1, len(want_null)),
            'seen': _circuit_part([(w, g) for w, g, s in items if s]),
            'unseen': _circuit_part([(w, g) for w, g, s in items if not s])}


def _same(want, got):
    if isinstance(want, (int, float)) and isinstance(got, (int, float)) and not isinstance(got, bool):
        return abs(got - want) <= .01 * abs(want)
    return want == got


def design_scores(rows, specs):
    """specs: สเปกที่อ่านได้ต่อข้อ หรือ None ถ้าตอบ JSON ไม่ได้
    numbers: ทุกช่องที่เฉลยมีค่าคลาดไม่เกิน 1% และช่องที่เฉลยเป็น null ต้องตอบ null (คิดเฉพาะข้อที่เลือกวงจรถูกและไม่ใช่ unknown)"""
    right, numbers, exact = 0, [], 0
    for row, got in zip(rows, specs):
        want = row['want']
        if not got or got.get('circuit') != want['circuit']:
            continue
        right += 1
        if want['circuit'] == 'unknown':
            exact += 1
            continue
        ok = all(_same(v, got.get(k)) for k, v in want.items() if k != 'circuit')
        numbers.append(ok)
        exact += ok
    n = max(1, len(rows))
    unknown = [g for r, g in zip(rows, specs) if r['want']['circuit'] == 'unknown']
    said_unknown = [r for r, g in zip(rows, specs) if g and g.get('circuit') == 'unknown']
    return {'rows': len(rows), 'valid_json': sum(g is not None for g in specs) / n,
            'circuit': right / n, 'numbers': sum(numbers) / max(1, len(numbers)), 'exact': exact / n,
            'unknown_recall': sum(bool(g) and g.get('circuit') == 'unknown' for g in unknown) / max(1, len(unknown)),
            'unknown_precision': sum(r['want']['circuit'] == 'unknown' for r in said_unknown) / max(1, len(said_unknown))}


def rules_answers(rows):
    """ตัวเทียบงานออกแบบ: กฎจับคำตัวเดียวกับที่เว็บใช้เมื่อไม่มีโมเดล"""
    from pcb_checker.design.rules import parse_rules
    return [design_answer(parse_rules(r['text'])) for r in rows]


def table_answers(rows):
    """ตัวเทียบ: ตารางที่ซ่อนรุ่น test_only ดูขาชุดเดียวกับที่โมเดลเห็น
    งาน circuit: ตารางวงจร (circuits.json) ที่ซ่อนรุ่น test_only ตอบหมวดเฉพาะรุ่นที่รู้จัก ที่เหลือ null"""
    if rows and rows[0].get('task') == 'circuit':
        circuits = CircuitTable.load(hide_test_only=True)
        return [circuit_answer([(e['kind'], e['name']) if (e := circuits.match(v)) else None for v in r['values']])
                for r in rows]
    table = Table.load(hide_test_only=True)
    return [current_answer([estimate([Pin(*q) for q in pins], table) for pins in r['pins']]) for r in rows]


def keyword_answers(rows):
    return [json.dumps({str(i): keyword_rule(n) for i, n in enumerate(r['names'], 1)}) if r['task'] == 'nets' else ''
            for r in rows]


def add_shots(rows, train, n, seed=2026):
    """ใส่ตัวอย่างถาม-ตอบ n คู่จากชุดเทรนก่อนคำถามจริง (few-shot) ทุกข้อของงานเดียวกันได้ตัวอย่างชุดเดียวกัน
    เลือกจากครึ่งที่สั้นกว่าเพื่อไม่ให้ prompt ยาวเกิน งานออกแบบเวียนให้ครบทุกวงจร"""
    picked = {}
    for key in {(r['task'], r.get('variant')) for r in rows}:
        pool = sorted((r for r in train if (r['task'], r.get('variant')) == key),
                      key=lambda r: sum(len(m['content']) for m in r['messages'][1:]))
        if key[0] != 'design':  # ประโยคงานออกแบบสั้นอยู่แล้ว ใช้ทั้งหมดเพื่อให้มีครบทุกวงจร
            pool = pool[:max(n, len(pool) // 2)]
        random.Random(seed).shuffle(pool)
        if key[0] == 'design':
            turn = Counter()
            order = []
            for r in pool:
                order.append((turn[r['want']['circuit']], r))
                turn[r['want']['circuit']] += 1
            pool = [r for _, r in sorted(order, key=lambda x: x[0])]
        picked[key] = [m for r in pool[:n] for m in r['messages'][1:]]
    return [{**r, 'messages': [r['messages'][0], *picked[r['task'], r.get('variant')], *r['messages'][1:]]} for r in rows]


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
        prompts = [tok.apply_chat_template(r['messages'][:-1], tokenize=False, add_generation_prompt=True, enable_thinking=False)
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


def show_circuit(r):
    print(f'\nบอกหมวดวงจร: {r["items"]} IC  ถูก {r["accuracy"]:.1%}  JSON ถูกรูปแบบ {r["valid_json"]:.0%}')
    print(f'  ตอบ null: precision {r["null_precision"]:.0%}  recall {r["null_recall"]:.0%}')
    for k, title in (('seen', 'รุ่นที่เคยเห็น'), ('unseen', 'รุ่นที่ไม่เคยเห็น')):
        print(f'  {title}: {r[k]["items"]} IC  ถูก {r[k]["accuracy"]:.1%}')


def show(result):
    for v, title in (('named', 'ชื่อเส้นจริง'), ('auto', 'ชื่ออัตโนมัติ/ไม่มีชื่อ')):
        r = result[v]
        print(f'\n{title}: {r["nets"]} เส้น  ถูก {r["accuracy"]:.1%}  macro-F1 {r["macro_f1"]:.3f}  JSON ถูกรูปแบบ {r["valid_json"]:.0%}')
        print('  เฉลย \\ ตอบ' + ''.join(f'{g:>9}' for g in (*ROLES, 'invalid')))
        for w in ROLES:
            print(f'  {w:<11}' + ''.join(f'{n:>9}' for n in r['confusion'][w].values()) + f'   recall {r["per_role"][w]["recall"]:.0%}')
    if result['summary_safe'] is not None:
        print(f'\nข้อความสรุปที่ตัวเลขและเส้นถูกครบ: {result["summary_safe"]:.0%}')


def show_design(r):
    print(f'\nออกแบบจากประโยค: {r["rows"]} ประโยค  เลือกวงจรถูก {r["circuit"]:.1%}  ตัวเลขถูกครบ {r["numbers"]:.1%}  '
          f'ถูกทั้งก้อน {r["exact"]:.1%}  JSON ถูกรูปแบบ {r["valid_json"]:.0%}')
    print(f'  วงจรที่ทำไม่ได้: หาเจอ (recall) {r["unknown_recall"]:.0%}  ตอบ unknown ถูก (precision) {r["unknown_precision"]:.0%}')


def wrong_data(mode, task):
    """กฎจับคำใช้กับงานหน้าที่เส้น ตารางใช้กับงานเดากระแสและงานบอกหมวดวงจร --rules ใช้กับงานออกแบบ โมเดลใช้ได้ทุกงาน"""
    if mode == 'rules' and task != 'design':
        return '--rules ใช้กับ test_design.jsonl หรือ test_design_human.jsonl เท่านั้น'
    if mode == 'keyword' and task not in ('nets', 'summary'):
        return '--keyword ใช้กับ test.jsonl เท่านั้น'
    if mode == 'table' and task not in ('current', 'circuit'):
        return '--table ใช้กับ test_current.jsonl หรือ test_circuit.jsonl'
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--keyword', action='store_true')
    ap.add_argument('--table', action='store_true', help='ตัวเทียบตารางอย่างเดียว สำหรับงานเดากระแส')
    ap.add_argument('--rules', action='store_true', help='กฎจับคำ สำหรับงานออกแบบวงจรจากประโยค')
    ap.add_argument('--model')
    ap.add_argument('--adapter')
    ap.add_argument('--name')
    ap.add_argument('--batch', type=int, default=8)
    ap.add_argument('--shots', type=int, default=0, help='จำนวนตัวอย่างจากชุดเทรนที่ใส่ใน prompt')
    ap.add_argument('--limit', type=int, help='ใช้แค่กี่ข้อแรก สำหรับลองว่ารันได้')
    ap.add_argument('--data', default=ROOT / 'data' / 'test.jsonl')
    args = ap.parse_args()
    if args.keyword + args.table + args.rules + bool(args.model) != 1:
        ap.error('เลือก --keyword, --table, --rules หรือ --model อย่างใดอย่างหนึ่ง')
    rows = load(args.data)[:args.limit]
    if args.shots:
        if not args.model:
            ap.error('--shots ใช้กับ --model เท่านั้น')
        rows = add_shots(rows, load(ROOT / 'data' / 'train.jsonl'), args.shots)
    task = rows[0]['task'] if rows else 'nets'
    current = task in ('current', 'circuit')
    mode = 'keyword' if args.keyword else 'table' if args.table else 'rules' if args.rules else 'model'
    if problem := wrong_data(mode, task):
        ap.error(problem)
    texts = (keyword_answers(rows) if args.keyword else table_answers(rows) if args.table
             else rules_answers(rows) if args.rules else model_answers(rows, args.model, args.adapter, args.batch))
    if task == 'design':
        result = design_scores(rows, [parse_design(t) for t in texts])
        show_design(result)
    elif task == 'circuit':
        result = circuit_scores(rows, [parse_circuits(t, len(r['want'])) for r, t in zip(rows, texts)])
        show_circuit(result)
    elif current:
        result = current_scores(rows, [parse_currents(t, len(r['want'])) for r, t in zip(rows, texts)])
        show_current(result)
    else:
        result = score(rows, texts)
        if args.keyword:
            result['summary_safe'] = None  # กฎจับคำไม่ได้ทำงานสรุป
        show(result)
    name = args.name or ('keyword' if args.keyword else f'table-{task}' if args.table else 'rules-design' if args.rules else 'model')
    out = ROOT / 'results' / f'{name}.json'
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({'args': {k: str(v) for k, v in vars(args).items() if k != 'data'}, **result,
                               **({} if args.keyword or args.table or args.rules else {'answers': texts})}, ensure_ascii=False, indent=1), encoding='utf-8')
    print(f'\nเก็บผลที่ results/{name}.json')


if __name__ == '__main__':
    main()
