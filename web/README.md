# เว็บตรวจ PCB

## ลองบนเครื่องตัวเอง (PowerShell ในโฟลเดอร์ Project)

```powershell
.venv\Scripts\python -m web
```

แล้วเปิด http://127.0.0.1:8000

## เปิดให้คนในสาขาใช้ (Ubuntu)

```bash
python3 -m venv .venv-web && .venv-web/bin/pip install -r requirements.txt
.venv-web/bin/python -m web --host 0.0.0.0 --port 8000
```

คนที่อยู่ในเครือข่ายเดียวกันเปิด `http://IP-ของเครื่อง:8000` ดู IP ด้วย `hostname -I`
เว็บไม่มีการล็อกอินและไม่ได้เข้ารหัส ใช้ในเครือข่ายมหาลัยเท่านั้น อย่าเปิดออกอินเทอร์เน็ต

## ไฟล์ที่รับได้

- Gerber เป็น `.zip` (จำเป็น)
- ไฟล์โปรเจกต์ (ไม่บังคับ): `.json` ของ EasyEDA Standard (หน้า PCB → File → Export → EasyEDA Source) หรือ `.kicad_pcb`
  ระบบดูจากเนื้อไฟล์ว่าเป็นแบบไหน ถ้าแนบ จะได้ชื่อเส้น ค่าเดากระแส และข้อแนะนำการต่อวงจร

## ต่อกับโมเดลที่เทรนแล้ว

ตั้ง `PCB_MODEL_URL` เป็นที่อยู่ของเซิร์ฟเวอร์โมเดลแบบ OpenAI ก่อนเปิดเว็บ เช่น

```bash
PCB_MODEL_URL=http://127.0.0.1:8092/v1 .venv-web/bin/python -m web --host 0.0.0.0
```

บนโน้ตบุ๊ก (ไม่ต้องใช้คอมอาจารย์) เปิดโมเดลด้วย `D:\pcb-model\start-model.ps1` ซึ่งใช้รุ่น 2
ที่บอกหมวดวงจรของ IC ที่ตารางไม่รู้จักได้ด้วย ใส่ `-V1` ถ้าจะใช้รุ่น 1 เดิม (รุ่น 1 ไม่รู้งานนี้ เว็บจะบอกเฉพาะวงจรที่อยู่ในตาราง)

ถ้าไม่ตั้ง โมเดลล่ม หรือตอบผิดรูปแบบ เว็บใช้กฎจับคำ ตารางอุปกรณ์ และข้อความสำเร็จรูปแทน

## ปุ่มจัดเส้นใหม่ทั้งบอร์ด (Freerouting)

ตั้ง `PCB_FREEROUTING` เป็นที่อยู่ของ Freerouting 2.x ก่อนเปิดเว็บ ถ้าไม่ตั้ง ปุ่มนี้จะไม่แสดง

- Windows: ไฟล์ `freerouting-cli.exe` (มี Java ในตัว) เช่น
  `$env:PCB_FREEROUTING='C:\Users\HP\Desktop\Deep\Project\spikes\autoroute\tools\freerouting\freerouting-cli.exe'`
- Ubuntu: ไฟล์ `.jar` ต้องมี Java 21 ขึ้นไป (`java -version`) เช่น `PCB_FREEROUTING=$HOME/freerouting.jar`

ปุ่มกดได้เฉพาะบอร์ดที่แนบ .json ของ EasyEDA ไม่เกิน 30 เส้น ไม่มีพื้นทองแดง และไม่มี via
จัดได้ทีละงาน งานละไม่เกิน 60 วินาที

## ข้อจำกัดที่ตั้งไว้

ไฟล์ละไม่เกิน 20 MB, งานละไม่เกิน 2 นาที, ตรวจพร้อมกัน 2 งาน ที่เหลือต่อคิว, เก็บบอร์ดไว้ใน RAM 55 นาทีหลังใช้ครั้งล่าสุด สูงสุด 40 บอร์ด

ฟอนต์ในหน้าเว็บคือ IBM Plex Sans Thai (สัญญาอนุญาต OFL อยู่ใน `static/fonts/LICENSE.txt`) เก็บไว้ในโปรเจค เว็บจึงใช้ได้แม้เครื่องไม่ต่ออินเทอร์เน็ต
