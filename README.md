# PCB Checker

ตรวจ PCB จากไฟล์ Gerber (KiCad / EasyEDA) โปรเจควิชา Deep Learning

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

โมเดลทำ 3 งาน: บอกว่าเส้นไหนเป็นไฟ/กราวด์/สัญญาณ, สรุปผลตรวจเป็นภาษาไทย และเดากระแสของเส้นไฟ (งาน `current`)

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
