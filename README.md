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

## ข้อจำกัด

- รองรับบอร์ด 1-2 ชั้น เกณฑ์อยู่ใน `pcb_checker/limits.json` (อิง JLCPCB)
- ความกว้างเส้นคิดว่าทั้งเส้นรับกระแสเท่าที่กรอก เส้นแยกที่กินไฟน้อยจึงอาจถูกเตือนด้วย

## บอร์ดตัวอย่าง

มาจากชุดทดสอบของ [gerbonara](https://gitlab.com/gerbolyze/gerbonara) ที่มาเดิมอยู่ใน README/SOURCE ของแต่ละโฟลเดอร์
(`kicad_old` สัญญาอนุญาต CC BY-SA)

## ชุดข้อมูลและการวัดผล

```text
python -m dataset.build               สร้าง data/train, val, test ใหม่ (test ถูกล็อกไว้)
python -m train.evaluate --keyword    วัดผลกฎจับคำบน test
python -m train.evaluate --model Qwen/Qwen3-1.7B --name before    วัดโมเดลก่อนเทรน (ต้องมี GPU)
```

ที่มาของบอร์ดจริงอยู่ใน `data/SOURCES.md` ผลวัดอยู่ใน `results/`

วิธีเทรนบนเครื่อง Ubuntu อยู่ใน [train/README.md](train/README.md)

หน้าเว็บและวิธีเปิดใช้อยู่ใน [web/README.md](web/README.md)
