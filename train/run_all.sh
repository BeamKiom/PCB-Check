#!/usr/bin/env bash
# เช็กเครื่อง -> วัดก่อนเทรน -> เทรน -> วัดหลังเทรน -> ตารางเทียบ
# ใช้: bash train/run_all.sh [ชื่อ] [โมเดล] [ตัวเลือกเทรนเพิ่ม เช่น --4bit]
# หลุดกลางทางให้สั่งซ้ำบรรทัดเดิม ส่วนที่เสร็จแล้วจะถูกข้าม
set -euo pipefail
cd "$(dirname "$0")/.."
name=${1:-qwen}
model=${2:-Qwen/Qwen3-1.7B}
extra=("${@:3}")
py=${PYTHON:-python}

$py -m train.train --check
[ -f "results/$name-before.json" ] || $py -m train.evaluate --model "$model" --name "$name-before"
if [ ! -f "out/$name/history.json" ]; then
  [ -d "out/$name" ] || $py -m train.train --smoke --model "$model" --name "$name" "${extra[@]}"
  $py -m train.train --resume --model "$model" --name "$name" "${extra[@]}"
fi
[ -f "results/$name-after.json" ] || $py -m train.evaluate --model "$model" --adapter "out/$name/best" --name "$name-after"
$py -m train.evaluate --keyword > /dev/null
$py -m train.compare keyword "$name-before" "$name-after"
