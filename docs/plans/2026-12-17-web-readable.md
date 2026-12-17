# หน้าผลตรวจที่อ่านง่าย Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** แถบขวาของหน้าตรวจมีกล่องสรุป 3 กล่อง แท็บ 3 แท็บ ปุ่มตรวจติดล่าง เส้นไฟย่อได้ และตัวหนังสืออ่านง่ายขึ้น

**Architecture:** แก้เฉพาะ `web/static/index.html`, `style.css`, `app.js` ไม่แตะ API ข้อมูลที่ใช้มีอยู่แล้วใน `board` (advice, circuits) และผลของ `/check` (issues, passed, skipped)

**Tech Stack:** HTML/CSS/JS ล้วน, FastAPI TestClient สำหรับทดสอบว่าหน้าเว็บมีโครงที่ต้องการ

**Spec:** `docs/2026-12-17-web-readable-design.md`

## Global Constraints
- ไม่เพิ่มไลบรารี ไม่เปลี่ยนหน้าแรก ไม่เปลี่ยน API ไม่เปลี่ยนข้อความผลตรวจที่มาจากเซิร์ฟเวอร์
- ข้อความบนหน้าเว็บเป็นภาษาไทย ปุ่มกดได้ต้องสูงอย่างน้อย 40px
- สีใช้ตัวแปรเดิมใน `:root` (เขียว PCB / ทอง) เนื้อหาในแถบขวา 17px

## Review Focus
1. บอร์ดไม่มีไฟล์โปรเจกต์: แท็บวงจรต้องบอกวิธีแนบไฟล์ กล่องข้อแนะนำขึ้น "ไม่มีไฟล์โปรเจกต์" ไม่ใช่ 0
2. แก้กระแสหลังตรวจแล้ว: กล่องสรุปต้องบอกว่าผลเก่า ("แก้ข้อมูลแล้ว กดตรวจอีกครั้ง") ไม่ใช่โชว์ตัวเลขเดิมเหมือนยังใช้ได้
3. กด "เปลี่ยนบอร์ด" แล้วเปิดบอร์ดใหม่: แท็บกลับไปที่ผลตรวจ กล่องสรุปกลับเป็น "ยังไม่ได้ตรวจ"
4. คลิกเส้นบนภาพแล้ว "ตั้งเป็นเส้นไฟ": ต้องสลับไปแท็บเส้นไฟ ให้เห็นแถวใหม่และช่องที่ถูกเลือก
5. จอแคบ (< 900px): แท็บและปุ่มตรวจยังใช้ได้ ปุ่มตรวจไม่บังเนื้อหาท้ายสุด

ข้อ 1–5 ทดสอบในเบราว์เซอร์ใน Task 3 เพราะโปรเจกต์ไม่มีชุดทดสอบ JS

---

### Task 1: โครงแท็บ กล่องสรุป และปุ่มตรวจติดล่าง

**Files:** Modify `web/static/index.html`, `web/static/app.js`, `web/static/style.css`; Test `tests/test_web.py`

**Interfaces — Produces:**
- ใน `index.html` ภายใน `<aside>`: `#summary` มีปุ่ม 3 ปุ่ม `#sum-issues`, `#sum-advice`, `#sum-passed` (แต่ละปุ่มมี `data-tab`)
- แถบแท็บ `role="tablist"` ปุ่ม `data-tab="result|circuits|rails"` และแผง `#tab-result`, `#tab-circuits`, `#tab-rails` (`role="tabpanel"`)
- ส่วนท้าย `#check-bar` ที่มี `#check` และ `#check-error` (ย้ายออกจากส่วนเส้นไฟ)
- ใน `app.js`: `showTab(name: 'result'|'circuits'|'rails')` และ `drawSummary()` (อ่าน `issues`, `checked`, `stale`, `board.advice`, `board.has_design`, จำนวน passed ล่าสุด)

- [ ] **Step 1:** เขียน `test_results_page_has_tabs_summary_and_check_bar` ใน `tests/test_web.py`: `client.get('/')` แล้ว assert ว่ามี `id="summary"`, `id="tab-result"`, `id="tab-circuits"`, `id="tab-rails"`, `role="tablist"`, `id="check-bar"` และ `#check` อยู่ใน `#check-bar` (หาตำแหน่ง `id="check-bar"` < `id="check"`)
- [ ] **Step 2:** รัน `.venv/Scripts/python.exe -m pytest tests/test_web.py -k tabs -q` Expected: FAIL
- [ ] **Step 3:** แก้ HTML ตาม Interfaces; ผลตรวจ+ข้อแนะนำไปอยู่ `#tab-result`, `#circuits-box` ไป `#tab-circuits` (รวม `#no-design` ฉบับวงจร), เส้นไฟไป `#tab-rails`. JS: `showTab` ตั้ง `aria-selected` และ `hidden`; `start()` เรียก `showTab('result')` และ `drawSummary()`; หลังตรวจเสร็จ `showTab('result')`; `stale()` เรียก `drawSummary()`; `picked-add` เรียก `showTab('rails')`. ก่อนกดตรวจ แท็บผลตรวจมีกล่องชวน "ตรวจความกว้างเส้นไฟ: ดูกระแสในแท็บเส้นไฟ แล้วกดตรวจบอร์ด"
- [ ] **Step 4:** รันซ้ำ Expected: PASS แล้วรันทั้งชุด Expected: ผ่านหมด
- [ ] **Step 5:** commit "Results page: summary boxes, tabs and a fixed check button"

### Task 2: การ์ดอ่านง่าย และเส้นไฟย่อได้

**Files:** Modify `web/static/app.js`, `web/static/style.css`

- [ ] **Step 1:** `drawRails()`: แถวหลัก = ชื่อ ช่องกระแส ป้าย "⚠ ไม่แน่ใจ" (ถ้ามี) ปุ่มลบ และปุ่มลูกศร `aria-expanded` กางรายละเอียด (`railInfo` + รายชื่ออุปกรณ์) เริ่มต้นพับ
- [ ] **Step 2:** `drawCircuits()`: `#board-line` เป็นบรรทัดสั้น "พบ N วงจร (จากตาราง X จากโมเดล Y)" ไม่ซ้ำการ์ด; ตัวเลขที่ตามด้วย V/mm/A/kΩ/Ω/Hz ในข้อความการ์ดและข้อแนะนำห่อด้วย `<strong>` ด้วยฟังก์ชัน `withNumbers(text: string) -> Node[]` (สร้าง text node ไม่ใช้ innerHTML)
- [ ] **Step 3:** CSS: เนื้อหาแถบขวา 17px line-height 1.7, หัวการ์ด 18px สีเข้ม รายละเอียด 15px สีเทา, กล่องสรุปมีพื้นอ่อนตามสี (danger-soft / warn-soft / เขียวอ่อน) ตัวเลขใหญ่ 28px
- [ ] **Step 4:** รันทั้งชุด Expected: ผ่านหมด; commit "Readable cards and collapsible rail rows"

### Task 3: ตรวจในเบราว์เซอร์

- [ ] **Step 1:** เปิด `pcb-web-model` + proxy, อัปโหลดบอร์ด Geo (มีไฟล์โปรเจกต์) และ Power-Supply แบบ Gerber อย่างเดียว ตรวจ Review Focus ข้อ 1–5 ทีละข้อ ไม่มี error ใน console
- [ ] **Step 2:** ภาพหน้าจอที่ 1366×768 และ 375px ส่งให้ผู้ใช้
