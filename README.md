# PCB Studio: Design & Check

ตรวจ PCB จากไฟล์ Gerber (KiCad / EasyEDA) และออกแบบวงจรจากประโยคภาษาไทย
โปรเจกต์วิชา Deep Learning สาย B (Fine-tune LLM): จูน Qwen3-1.7B ด้วย LoRA

โมเดลอ่านประโยคและเดาหน้าที่ของเส้น ส่วนตัวเลขมาจากสูตรและตาราง โปรแกรมตรวจคำตอบของโมเดลทุกครั้ง

## ผลเทียบบนชุดทดสอบเดียวกัน (โมเดลรุ่น 3)

| งาน | จำนวน | กฎ/ตาราง | ก่อนจูน | ใส่ตัวอย่างใน prompt | หลังจูน |
|---|---|---|---|---|---|
| ประโยค → สเปกวงจร ถูกทั้งก้อน | 200 | 79.5% | 40.5% | 90.0% | **94.5%** |
| ประโยคภาษาพูด (AI เขียน) | 44 | 56.8% | 40.9% | 77.3% | **86.4%** |
| เดากระแสของเส้นไฟ ตรงขั้น | 404 | 67.8% | 8.7% | 30.9% | **91.8%** |
| บอกหมวดวงจรของ IC | 476 | 33.6% | 16.0% | 44.7% | **91.8%** |
| หน้าที่ของเส้น (ไม่มีชื่อ) | 298 | 61.7% | 57.4% | 62.1% | **86.9%** |

- การจูนจำเป็นกับงานเดากระแสและหมวดวงจร ส่วนงานอ่านประโยค แค่ใส่ตัวอย่างใน prompt ก็ได้ 90.0%
- LoRA rank 8 ได้ผลใกล้เคียง rank 16 ที่ใช้อยู่ ([ตารางเทียบ](docs/บันทึกงาน.md))

ข้อจำกัด: ชุด 200 ประโยคมีประโยคซ้ำ ถ้านับประโยคละครั้งเหลือ 160 ประโยค (หลังจูน 96.2%, ใส่ตัวอย่างใน prompt 90.6%)
หลังจูนโมเดลปฏิเสธวงจรที่ทำไม่ได้ถูก 29 จาก 35 ประโยค (ก่อนจูนถูกครบ) ซึ่งไม่ซ้ำกันจริงแค่ 4 ประโยค
และเฉลยงานเดากระแสมาจาก datasheet กับกฎ ไม่ใช่ค่าที่วัดจริง

## เอกสาร

- [บันทึกงาน](docs/บันทึกงาน.md): ลำดับการทดลอง ผล และสิ่งที่ต้องทำต่อ
- [บันทึกการใช้ AI](docs/บันทึกการใช้AI.md): AI ทำอะไร และผิดตรงไหน
- [AGENTS.md](AGENTS.md): กติกาสำหรับ AI ที่ช่วยเขียนโค้ด
- [train/README.md](train/README.md): วิธีเทรนและผลแต่ละรุ่น · [web/README.md](web/README.md): วิธีเปิดเว็บ
- [data/SOURCES.md](data/SOURCES.md): ที่มาและสัญญาอนุญาตของบอร์ดจริง

## ติดตั้ง

ต้องมี Python 3.12 ขึ้นไป

```
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
```

## ใช้งาน

```
.venv\Scripts\python -m pcb_checker บอร์ด.zip --current +12V=2
```

Gerber ที่ไม่มีชื่อเส้น ให้ตั้งชื่อเองด้วยพิกัด (mm):

```
.venv\Scripts\python -m pcb_checker samples\easyeda --net +12V@24,9.4,top --current +12V=2
```

บอร์ด EasyEDA Standard: ใส่ไฟล์ต้นฉบับ PCB (.json) เพิ่ม จะได้ชื่อเส้นและอุปกรณ์ ไม่ต้องใช้ `--net`

```
.venv\Scripts\python -m pcb_checker บอร์ด.zip --design บอร์ด.json --nets
.venv\Scripts\python -m pcb_checker บอร์ด.zip --design บอร์ด.json --current +12V=2
```

ทดสอบ: `.venv\Scripts\python -m pytest`

## หน้าเว็บ: เดากระแสและตรวจการต่อวงจร

ถ้าแนบไฟล์โปรเจกต์ (`.json` ของ EasyEDA หรือ `.kicad_pcb`) พร้อม Gerber หน้าเว็บจะ

- บอกว่าแต่ละเส้นไฟกว้างเท่าไหร่และรับกระแสได้ราวกี่ A
- เดากระแสของเส้นไฟจากอุปกรณ์ที่ต่ออยู่ (ข้อความขึ้นต้นด้วย "คาดว่า" และแก้ค่าเองได้)
  โมเดลเป็นคนเดา แล้วตรวจกับตาราง `pcb_checker/parts.json` ที่อ้างอิง datasheet เดาเกินหรือต่ำเกินจะใช้ค่าตารางแทน
- เตือนช่วงที่แคบผิดปกติบนเส้นไฟ
- ให้ข้อแนะนำการต่อวงจรตามหลักทั่วไป 4 ข้อ (`pcb_checker/wiring.py`): regulator ไม่มีตัวเก็บประจุ, ขา regulator ต่อผิด,
  LED ไม่มีตัวต้านทาน, ตัวเก็บประจุกลับขั้ว

- บอกชื่อวงจรบนบอร์ด เช่น "บอร์ดนี้มี: วงจรเรียงกระแส, ภาคจ่ายไฟแบบเชิงเส้น 5 V" (`pcb_checker/circuits.json`)
  IC ที่ตารางรู้จักจะคำนวณค่าตามสูตรใน datasheet (LM317, ตัวแบ่งแรงดัน feedback, NE555, TP4056, LED)
  ถ้าชื่อเส้นบอกแรงดันไว้ (เช่น `+5V`) จะเทียบให้ เกิน ±5% จะแนะนำค่า R มาตรฐาน E24 ที่ใกล้ที่สุด
  IC ที่ตารางไม่รู้จัก โมเดลเป็นคนเดาหมวด (ขึ้นว่า "คาดว่า")
- ตรวจระยะวางตัวเก็บประจุจากขาไฟของ IC (ไม่เกิน 15 mm) และไดโอด/ตัวเหนี่ยวนำของวงจร step-up/down (ไม่เกิน 10 mm)

ส่ง Gerber อย่างเดียวก็ยังตรวจได้ แต่ไม่มีค่าเดาและข้อแนะนำการต่อวงจร
บรรทัดคำสั่ง (`--design`) ยังรับแค่ `.json` ของ EasyEDA

## ข้อจำกัด

- รองรับบอร์ด 1-2 ชั้น เกณฑ์อยู่ใน `pcb_checker/limits.json` (อิง JLCPCB)
- ความกว้างเส้นคิดว่าทั้งเส้นรับกระแสเท่าที่กรอก เส้นแยกที่กินไฟน้อยจึงอาจถูกเตือนด้วย

## บอร์ดตัวอย่าง

มาจากชุดทดสอบของ [gerbonara](https://gitlab.com/gerbolyze/gerbonara) ที่มาเดิมอยู่ใน README/SOURCE ของแต่ละโฟลเดอร์
(`kicad_old` สัญญาอนุญาต CC BY-SA)

## ชุดข้อมูลและการวัดผล

โมเดลทำ 5 งาน: บอกว่าเส้นไหนเป็นไฟ/กราวด์/สัญญาณ, สรุปผลตรวจเป็นภาษาไทย, เดากระแสของเส้นไฟ (`current`),
บอกหมวดวงจรของ IC (`circuit`) และแปลงประโยคเป็นสเปกวงจร (`design`)

```text
python -m dataset.build               สร้าง data/train, val, test ใหม่ (test ถูกล็อกไว้)
python -m dataset.build --new-test    ยอมให้เขียนไฟล์ test ใหม่ (รวม data/test_current.jsonl) ผลที่เคยวัดอาจเทียบกันไม่ได้
python -m train.evaluate --keyword    วัดผลกฎจับคำบน test
python -m train.evaluate --model Qwen/Qwen3-1.7B --name before    วัดโมเดลก่อนเทรน (ต้องมี GPU)
python -m train.evaluate --table --data data/test_current.jsonl --name table-current    ตัวเทียบ "ตารางอย่างเดียว" ของงานเดากระแส
python -m train.evaluate --model Qwen/Qwen3-1.7B --adapter out/qwen/best --data data/test_current.jsonl --name qwen-after-current
python -m train.compare keyword qwen-before qwen-after table-current qwen-before-current qwen-after-current
python -m tools.wiring_review         รันกฎการต่อวงจรกับบอร์ดจริงทุกบอร์ด เขียน results/wiring_review.md
```

ที่มาของบอร์ดจริงอยู่ใน `data/SOURCES.md` ผลวัดอยู่ใน `results/`

วิธีเทรนบนเครื่อง Ubuntu อยู่ใน [train/README.md](train/README.md)

หน้าเว็บและวิธีเปิดใช้อยู่ใน [web/README.md](web/README.md)
