"""เทรนต่อ (LoRA) จากโมเดลสำเร็จรูป ด้วย data/train.jsonl

  python -m train.train --check      ดูว่าเครื่องพร้อมไหม
  python -m train.train --smoke      ลองเทรนไม่กี่ก้าว ให้รู้ว่า VRAM พอและโค้ดไม่พัง
  python -m train.train              เทรนจริง (ค้างกลางทางให้ใส่ --resume)
ใส่ --4bit เมื่อ VRAM ไม่พอ ผลอยู่ที่ out/<name>/
"""
import argparse
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
IGNORE = -100


def encode(tok, messages, max_len):
    """คำถามใช้รูปแบบเดียวกับตอนวัดผล คิด loss เฉพาะคำตอบ"""
    prompt = tok.apply_chat_template(messages[:2], tokenize=False, add_generation_prompt=True, enable_thinking=False)
    ask = tok(prompt, add_special_tokens=False)['input_ids']
    answer = tok(messages[2]['content'], add_special_tokens=False)['input_ids'] + [tok.eos_token_id]
    if len(ask) + len(answer) > max_len:
        raise ValueError(f'ตัวอย่างยาว {len(ask) + len(answer)} token เกิน --max-len {max_len}')
    return {'input_ids': ask + answer, 'labels': [IGNORE] * len(ask) + answer}


def pad(rows, pad_id):
    """เติมท้ายให้ยาวเท่ากันทั้งชุด"""
    size = max(len(r['input_ids']) for r in rows)
    return {'input_ids': [r['input_ids'] + [pad_id] * (size - len(r['input_ids'])) for r in rows],
            'labels': [r['labels'] + [IGNORE] * (size - len(r['labels'])) for r in rows],
            'attention_mask': [[1] * len(r['input_ids']) + [0] * (size - len(r['input_ids'])) for r in rows]}


def check():
    """คืน True ถ้าพร้อมเทรน"""
    import torch
    ok = torch.cuda.is_available()
    print('Python', sys.version.split()[0], '| torch', torch.__version__, '| CUDA', torch.version.cuda)
    if ok:
        free, total = torch.cuda.mem_get_info()
        print(f'การ์ดจอ {torch.cuda.get_device_name()}  VRAM ว่าง {free / 2**30:.1f} จาก {total / 2**30:.1f} GB')
        print('รองรับ bf16:', 'ใช่' if torch.cuda.is_bf16_supported() else 'ไม่')
    else:
        print('ไม่พบการ์ดจอ: ลองพิมพ์ nvidia-smi ถ้าไม่ขึ้นแปลว่า driver ยังไม่พร้อม ถ้าขึ้นแปลว่า torch เป็นรุ่น CPU')
    disk = shutil.disk_usage(ROOT).free / 2**30
    print(f'ดิสก์ว่าง {disk:.0f} GB' + ('' if disk > 15 else '  (ควรมีอย่างน้อย 15 GB)'))
    for name in ('train', 'val', 'test'):
        path = ROOT / 'data' / f'{name}.jsonl'
        found = path.exists()
        ok &= found
        print(f'data/{name}.jsonl', 'พบ' if found else 'ไม่พบ')
    print('พร้อมเทรน' if ok else 'ยังไม่พร้อม')
    return ok


def plot_loss(history, path):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(7, 4))
    for key, title in (('loss', 'train'), ('eval_loss', 'val')):
        points = [(h['epoch'], h[key]) for h in history if key in h]
        if points:
            ax.plot(*zip(*points), marker='o' if key == 'eval_loss' else None, label=title)
    ax.set(xlabel='epoch', ylabel='loss')
    ax.legend()
    fig.tight_layout()
    fig.savefig(path, dpi=150)


def train(args):
    import torch
    from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
    from transformers import AutoModelForCausalLM, AutoTokenizer, EarlyStoppingCallback, Trainer, TrainingArguments, set_seed
    gpu = torch.cuda.is_available()
    if not gpu and not args.cpu:
        raise SystemExit('ไม่พบการ์ดจอ รัน --check เพื่อดูสาเหตุ')
    set_seed(args.seed)
    out = ROOT / 'out' / (args.name + ('-smoke' if args.smoke else ''))
    if out.exists() and any(out.iterdir()) and not args.resume and not args.smoke:
        raise SystemExit(f'มี {out} อยู่แล้ว ใส่ --resume เพื่อเทรนต่อ หรือ --name ชื่ออื่น')

    tok = AutoTokenizer.from_pretrained(args.model)

    def rows(name):
        lines = (ROOT / 'data' / f'{name}.jsonl').read_text(encoding='utf-8').splitlines()
        data = [encode(tok, json.loads(s)['messages'], args.max_len) for s in lines]
        # smoke ใช้ตัวอย่างที่ยาวที่สุด ถ้า VRAM ไม่พอจะได้รู้ตั้งแต่ตอนนี้
        return sorted(data, key=lambda r: -len(r['input_ids']))[:args.batch * 10] if args.smoke else data

    half = torch.bfloat16 if gpu and torch.cuda.is_bf16_supported() else torch.float16 if gpu else torch.float32
    extra = {}
    if args.four_bit:
        from transformers import BitsAndBytesConfig
        extra['quantization_config'] = BitsAndBytesConfig(
            load_in_4bit=True, bnb_4bit_quant_type='nf4', bnb_4bit_use_double_quant=True, bnb_4bit_compute_dtype=half)
    model = AutoModelForCausalLM.from_pretrained(args.model, dtype=half, device_map={'': 0} if gpu else None, **extra)
    model.config.use_cache = False
    if args.four_bit:
        model = prepare_model_for_kbit_training(model)
    else:
        model.enable_input_require_grads()
    model = get_peft_model(model, LoraConfig(
        r=args.rank, lora_alpha=2 * args.rank, lora_dropout=.05, task_type='CAUSAL_LM',
        target_modules=['q_proj', 'k_proj', 'v_proj', 'o_proj', 'gate_proj', 'up_proj', 'down_proj']))
    model.print_trainable_parameters()

    pad_id = tok.pad_token_id if tok.pad_token_id is not None else tok.eos_token_id
    trainer = Trainer(
        model=model, train_dataset=rows('train'), eval_dataset=rows('val'),
        data_collator=lambda r: {k: torch.tensor(v) for k, v in pad(r, pad_id).items()},
        callbacks=[] if args.smoke else [EarlyStoppingCallback(early_stopping_patience=3)],
        args=TrainingArguments(
            output_dir=str(out), num_train_epochs=args.epochs, max_steps=5 if args.smoke else -1,
            per_device_train_batch_size=args.batch, per_device_eval_batch_size=args.batch,
            gradient_accumulation_steps=max(1, 16 // args.batch), gradient_checkpointing=True,
            learning_rate=args.lr, lr_scheduler_type='cosine', warmup_steps=0 if args.smoke else 20, weight_decay=.01,
            bf16=half == torch.bfloat16, fp16=half == torch.float16, use_cpu=not gpu,
            logging_steps=1 if args.smoke else 10, eval_strategy='steps', save_strategy='steps',
            eval_steps=5 if args.smoke else args.eval_steps, save_steps=5 if args.smoke else args.eval_steps,
            save_total_limit=2, load_best_model_at_end=True, metric_for_best_model='eval_loss', greater_is_better=False,
            prediction_loss_only=True, report_to=[], remove_unused_columns=False, seed=args.seed))
    has_checkpoint = args.resume and any(out.glob('checkpoint-*'))
    trainer.train(resume_from_checkpoint=True if has_checkpoint else None)
    if gpu:
        print(f'ใช้ VRAM สูงสุด {torch.cuda.max_memory_allocated() / 2**30:.1f} GB')
    if args.smoke:
        shutil.rmtree(out)
        print('ลองเทรนผ่าน เทรนจริงได้')
        return
    trainer.save_model(str(out / 'best'))
    tok.save_pretrained(str(out / 'best'))
    (out / 'history.json').write_text(json.dumps(
        {'args': vars(args), 'best_val_loss': trainer.state.best_metric, 'log': trainer.state.log_history}, indent=1), encoding='utf-8')
    (ROOT / 'results').mkdir(exist_ok=True)
    plot_loss(trainer.state.log_history, ROOT / 'results' / f'{args.name}_loss.png')
    print(f'เสร็จ: val loss ดีที่สุด {trainer.state.best_metric:.4f}  โมเดลอยู่ที่ {out / "best"}')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--check', action='store_true')
    ap.add_argument('--smoke', action='store_true')
    ap.add_argument('--resume', action='store_true')
    ap.add_argument('--4bit', dest='four_bit', action='store_true')
    ap.add_argument('--cpu', action='store_true', help='ยอมให้รันโดยไม่มีการ์ดจอ ใช้ทดสอบโค้ดเท่านั้น')
    ap.add_argument('--model', default='Qwen/Qwen3-1.7B')
    ap.add_argument('--name', default='qwen')
    ap.add_argument('--epochs', type=float, default=3)
    ap.add_argument('--batch', type=int, default=4)
    ap.add_argument('--lr', type=float, default=2e-4)
    ap.add_argument('--rank', type=int, default=16)
    ap.add_argument('--max-len', type=int, default=2048)
    ap.add_argument('--eval-steps', type=int, default=50)
    ap.add_argument('--seed', type=int, default=2026)
    args = ap.parse_args()
    if args.check:
        raise SystemExit(0 if check() else 1)
    train(args)


if __name__ == '__main__':
    main()
