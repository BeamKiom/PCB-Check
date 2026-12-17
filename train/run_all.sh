#!/usr/bin/env bash
# เช็กเครื่อง -> วัดก่อนเทรน -> เทรน -> วัดหลังเทรน -> ตารางเทียบ (งานชื่อเส้น/สรุป, งานเดากระแส, งานบอกหมวดวงจร, งานออกแบบ)
# ใช้: bash train/run_all.sh [ชื่อ] [โมเดล] [ตัวเลือกเทรนเพิ่ม เช่น --4bit]
# หลุดกลางทางให้สั่งซ้ำบรรทัดเดิม ส่วนที่เสร็จแล้วจะถูกข้าม
set -euo pipefail
cd "$(dirname "$0")/.."
name=${1:-qwen}
model=${2:-Qwen/Qwen3-1.7B}
extra=("${@:3}")
py=${PYTHON:-python}

$py -m train.train --check
cur=data/test_current.jsonl
cir=data/test_circuit.jsonl
des=data/test_design.jsonl
hum=data/test_design_human.jsonl
[ -f "results/$name-before.json" ] || $py -m train.evaluate --model "$model" --name "$name-before"
[ -f "results/$name-before-current.json" ] || $py -m train.evaluate --model "$model" --data $cur --name "$name-before-current"
[ -f "results/$name-before-circuit.json" ] || $py -m train.evaluate --model "$model" --data $cir --name "$name-before-circuit"
[ -f "results/$name-before-design.json" ] || $py -m train.evaluate --model "$model" --data $des --name "$name-before-design"
[ -f "results/$name-before-design-human.json" ] || $py -m train.evaluate --model "$model" --data $hum --name "$name-before-design-human"
if [ ! -f "out/$name/history.json" ]; then
  [ -d "out/$name" ] || $py -m train.train --smoke --model "$model" --name "$name" "${extra[@]}"
  $py -m train.train --resume --model "$model" --name "$name" "${extra[@]}"
fi
[ -f "results/$name-after.json" ] || $py -m train.evaluate --model "$model" --adapter "out/$name/best" --name "$name-after"
[ -f "results/$name-after-current.json" ] || \
  $py -m train.evaluate --model "$model" --adapter "out/$name/best" --data $cur --name "$name-after-current"
[ -f "results/$name-after-circuit.json" ] || \
  $py -m train.evaluate --model "$model" --adapter "out/$name/best" --data $cir --name "$name-after-circuit"
[ -f "results/$name-after-design.json" ] || \
  $py -m train.evaluate --model "$model" --adapter "out/$name/best" --data $des --name "$name-after-design"
[ -f "results/$name-after-design-human.json" ] || \
  $py -m train.evaluate --model "$model" --adapter "out/$name/best" --data $hum --name "$name-after-design-human"
$py -m train.evaluate --keyword > /dev/null
$py -m train.evaluate --table --data $cur --name table-current > /dev/null
$py -m train.evaluate --table --data $cir --name table-circuit > /dev/null
$py -m train.evaluate --rules --data $des --name rules-design > /dev/null
$py -m train.evaluate --rules --data $hum --name rules-design-human > /dev/null
$py -m train.compare keyword "$name-before" "$name-after" table-current "$name-before-current" "$name-after-current" \
  table-circuit "$name-before-circuit" "$name-after-circuit" \
  rules-design "$name-before-design" "$name-after-design" rules-design-human "$name-before-design-human" "$name-after-design-human"
