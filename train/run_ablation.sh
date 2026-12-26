#!/usr/bin/env bash
# การทดลองเพิ่ม 2 อย่าง: (1) โมเดลเดิม + ตัวอย่างใน prompt (few-shot)  (2) LoRA rank 8 ค่าอื่นเหมือนรุ่น 3 (qwen5)
# ใช้: bash train/run_ablation.sh    หลุดกลางทางให้สั่งซ้ำ ส่วนที่เสร็จแล้วจะถูกข้าม
set -euo pipefail
cd "$(dirname "$0")/.."
model=Qwen/Qwen3-1.7B
py=${PYTHON:-python}
ev() {  # ชื่อผล ไฟล์ข้อสอบ ตัวเลือกเพิ่ม
  [ -f "results/$1.json" ] || $py -m train.evaluate --model $model --data "data/$2.jsonl" --name "$1" "${@:3}"
}
$py -m train.train --check
ev fewshot test --shots 3 --batch 4
ev fewshot-current test_current --shots 3 --batch 4
ev fewshot-circuit test_circuit --shots 3 --batch 2
ev fewshot-design test_design --shots 7
ev fewshot-design-human test_design_human --shots 7
if [ ! -f out/qwen5-r8/history.json ]; then
  $py -m train.train --resume --model $model --name qwen5-r8 --rank 8 --batch 1
fi
a=(--adapter out/qwen5-r8/best)
ev qwen5-r8-after test "${a[@]}"
ev qwen5-r8-after-current test_current "${a[@]}"
ev qwen5-r8-after-circuit test_circuit "${a[@]}"
ev qwen5-r8-after-design test_design "${a[@]}"
ev qwen5-r8-after-design-human test_design_human "${a[@]}"
echo "ABLATION DONE"
