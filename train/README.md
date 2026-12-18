# เทรนบนเครื่อง Ubuntu + RTX 3080

แทน `ubuntu2` ด้วยชื่อผู้ใช้และที่อยู่ของเครื่องอาจารย์

## 1. ส่งโค้ดจากโน้ตบุ๊ก (PowerShell ในโฟลเดอร์ Project)

```powershell
git bundle create pcb.bundle main
scp pcb.bundle ubuntu2:~/
```

## 2. ติดตั้งครั้งแรก (บน Ubuntu)

```bash
nvidia-smi                                  # ต้องเห็น RTX 3080
git clone -b main ~/pcb.bundle ~/pcb && cd ~/pcb
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-train.txt
python -m train.train --check               # ต้องลงท้ายว่า "พร้อมเทรน"
```

## 3. รันทั้งหมด

```bash
tmux new -s train                           # ปิดโน้ตบุ๊กได้ งานไม่หยุด
cd ~/pcb && source .venv/bin/activate
bash train/run_all.sh qwen
```

script จะวัดโมเดลก่อนเทรน ลองเทรน 5 ก้าว เทรนจริง วัดซ้ำ แล้วพิมพ์ตารางเทียบ 3 ตาราง
(งานชื่อเส้น/สรุปจาก `data/test.jsonl`, งานเดากระแสจาก `data/test_current.jsonl`
และงานบอกหมวดวงจรจาก `data/test_circuit.jsonl`)
ถ้าเทรนเสร็จไปแล้ว สั่งบรรทัดเดิมซ้ำได้ จะวัดเฉพาะส่วนที่ยังไม่มีผล

วัดทีละส่วนเอง:

```bash
python -m train.evaluate --table --data data/test_current.jsonl --name table-current   # ตารางอย่างเดียว ไม่ใช้ GPU
python -m train.evaluate --model Qwen/Qwen3-1.7B --adapter out/qwen/best --data data/test_current.jsonl --name qwen-after-current
python -m train.evaluate --table --data data/test_circuit.jsonl --name table-circuit   # ตารางวงจรอย่างเดียว
python -m train.evaluate --rules --data data/test_design.jsonl --name rules-design   # กฎจับคำงานออกแบบ ไม่ใช้ GPU
python -m train.evaluate --model Qwen/Qwen3-1.7B --adapter out/qwen/best --data data/test_circuit.jsonl --name qwen-after-circuit
python -m train.compare keyword qwen-before qwen-after table-current qwen-before-current qwen-after-current \
  table-circuit qwen-before-circuit qwen-after-circuit
```
ออกจาก tmux โดยไม่หยุดงาน: กด `Ctrl+b` แล้ว `d` กลับเข้าไปดู: `tmux attach -t train`
ครั้งแรกจะโหลดโมเดลจาก Hugging Face เครื่องต้องต่อเน็ต

## ผลรุ่น 2 (4 งาน, 16-17 ธ.ค. 2569)

เทรน 3 รอบ ทุกรอบงานบอกหมวดวงจรได้ราว 89% (ตารางอย่างเดียว 33.6%, ก่อนเทรน 16.0%)
แต่งานเดาบทบาทเส้นที่ไม่มีชื่อต่ำกว่ารุ่น 1 (90.3%) อยู่ 2.7-4.1 จุดทุกรอบ

| รอบ | ข้อมูล train | ชื่อจริง | ไม่มีชื่อ | กระแสตรงขั้น | หมวดวงจร |
|---|---|---|---|---|---|
| รุ่น 1 (`qwen`) | 3 งาน | 96.0% | 90.3% | 88.1% | - |
| `qwen2` | + วงจร 728 | 94.6% | 87.6% | 84.7% | 89.5% |
| `qwen3` | กระแส x2, วงจรครึ่งเดียว | 95.6% | 86.2% | 92.1% | 89.3% |
| `qwen4` | `qwen3` + ชื่ออัตโนมัติอีก 4 รอบ | 93.0% | 87.6% | 88.6% | 88.2% |

เลือก `qwen3` ทำเป็น `pcb-qwen3-1.7b-v2-q8_0.gguf` (sha256 `c58b22d8…`) สัดส่วนข้อมูลอยู่ใน `dataset/build.py`
(`CURRENT_REPEAT = 2`, `CIRCUIT_SHARE = .5`, `AUTO_REPEAT = 0`) `data/train.jsonl` ใน repo คือชุดที่เทรน `qwen3` ตรงทุกไบต์

## งานที่ 5 รุ่น 3: ประโยค → สเปกวงจร (17 ธ.ค. 2569)

- ข้อมูลเทรน `dataset/synth_design.py`: train 1,200 · val 150 ตัวอย่างสังเคราะห์จากแม่แบบประโยค วงจรละ 12 แบบ + วงจรที่ไม่รองรับ (ราว 15%)
- `data/test_design.jsonl` 200 ตัวอย่าง ใช้เฉพาะแม่แบบลำดับที่หาร 5 ลงตัว ซึ่งไม่อยู่ในชุดเทรน
- `data/test_design_human.jsonl` 44 ประโยค (`data/design_human.txt`): **ผู้พัฒนาเขียนเอง** โดยเลียนแบบสำนวนนักศึกษา
  ไม่ใช่นักศึกษาเขียนจริง (ผู้ใช้ให้เขียนแทน 17 ธ.ค.) รูปประโยคไม่ซ้ำกับแม่แบบในชุดเทรน (test ตรวจซ้ำ)
  เฉลยทุกประโยคผ่าน `check_spec` และออกแบบได้จริงโดยตัวคำนวณเดิมตรวจซ้ำผ่าน

### ผลรุ่น 3 (`qwen5`, เทรน 17-18 ธ.ค. 2569)

เทรนรอบเดียวผ่านเกณฑ์ (งานเดิมลดไม่เกิน 2 จุดจาก `qwen3`) ค่าเทรนเหมือนรุ่น 2 ทุกอย่าง:
`bash train/run_all.sh qwen5 Qwen/Qwen3-1.7B --batch 1` (ค่าเริ่มต้น `--batch 4` ใช้ VRAM เกิน 10 GB)
หยุดเองที่ epoch 2.4 (val loss ดีสุด 0.0107)

| งาน | `qwen3` (รุ่น 2) | `qwen5` (รุ่น 3) |
|---|---|---|
| ชื่อเส้นจริง | 95.6% | 95.0% |
| ไม่มีชื่อ | 86.2% | 86.9% |
| กระแสตรงขั้น | 92.1% | 91.8% |
| หมวดวงจร | 89.3% | 91.8% |

| ออกแบบจากประโยค: ถูกทั้งก้อน | กฎจับคำ | ก่อนเทรน | หลังเทรน |
|---|---|---|---|
| `test_design` 200 ประโยค (แม่แบบที่ไม่เคยเห็น) | 79.5% | 40.5% | 94.5% |
| `test_design_human` 44 ประโยค (ผู้พัฒนาเขียน) | 56.8% | 40.9% | 86.4% |

หลังเทรนหาวงจรที่ทำไม่ได้เจอ 83% (กฎจับคำ 46-50%) ตัวเลขถูกครบ 100% / 97.1%
ไฟล์ `pcb-qwen3-1.7b-v3-q8_0.gguf` 1.83 GB sha256 `0925d5819162a142cb4d9716aa4d1a9c7e56889996e808058152a0c47982526a`
(รวม LoRA ด้วย `merge_and_unload` แล้ว `llama.cpp/convert_hf_to_gguf.py --outtype q8_0` เหมือนรุ่น 2)

## 4. เอาผลกลับมา (PowerShell)

```powershell
scp -r ubuntu2:~/pcb/results .
scp -r ubuntu2:~/pcb/out/qwen/best out/qwen
```

## ถ้ามีปัญหา

| อาการ | แก้ |
|---|---|
| `CUDA out of memory` | `bash train/run_all.sh qwen Qwen/Qwen3-1.7B --4bit` ยังไม่พอให้เติม `--batch 2` |
| หลุดหรือไฟดับกลางทาง | สั่งบรรทัดเดิมซ้ำ จะทำต่อจาก checkpoint ล่าสุด |
| `--check` ไม่พบการ์ดจอ แต่ `nvidia-smi` เห็น | driver เก่ากว่าที่ torch ต้องการ ให้อัปเดต driver |
| แก้ชุดข้อมูลแล้วจะเทรนใหม่ | ใช้ชื่อใหม่ เช่น `bash train/run_all.sh qwen-v2` |

ลองโมเดลตัวที่สอง: `bash train/run_all.sh smollm HuggingFaceTB/SmolLM3-3B --4bit`

## ค่าที่ใช้

LoRA rank 16, learning rate 2e-4, 3 epoch, ครั้งละ 16 ตัวอย่าง (4 x 4) หยุดเองเมื่อ val loss ไม่ดีขึ้น 3 ครั้งติด
และเลือกรุ่นที่ val loss ต่ำสุด ห้ามใช้ผล test มาเลือกค่าเหล่านี้
