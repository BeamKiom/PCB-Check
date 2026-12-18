"""จุดที่รีวิวทั้ง branch พบ (18 ธ.ค. 2569) แต่ละ test ไม่ผ่านก่อนแก้"""
import pytest
from fastapi.testclient import TestClient

from pcb_checker import design, interpret
from pcb_checker.design.spec import check_spec
from web import app as web

client = TestClient(web.app)


# 1. ค่าชนิดแปลก (list/dict) ต้องได้ข้อความไทย ไม่ล้มเป็น 500
@pytest.mark.parametrize('spec', [{'circuit': []}, {'circuit': {'a': 1}}, {'circuit': 'led', 'color': ['red']}])
def test_unhashable_values_give_thai_problem(spec):
    assert isinstance(check_spec(spec).problem, str)
    r = client.post('/api/design/build', json={'spec': spec})
    assert r.status_code == 422 and isinstance(r.json()['detail'], str)


@pytest.mark.parametrize('answer', ['{"circuit": ["lm317"]}', '{"circuit": {"a": 1}}'])
def test_model_answer_with_unhashable_circuit_falls_back_to_rules(monkeypatch, answer):
    monkeypatch.setattr(interpret, 'ask', lambda m, timeout=60: answer)
    spec, by = design.parse('ไฟกะพริบ 2 Hz ใช้ถ่าน 9V')
    assert by == 'rules' and spec['circuit'] == '555_astable'
    assert client.post('/api/design/parse', json={'text': 'ไฟกะพริบ 2 Hz'}).status_code == 200


# 2. LM317 ค่าเดียว 1.25 V พอดี: ไม่ล้ม บอกเหตุผล
def test_lm317_exactly_reference_voltage_is_refused_not_crash():
    d = design.build({'circuit': 'lm317', 'vout_v': 1.25})
    assert isinstance(d, str) and '1.25' in d
    assert not isinstance(design.build({'circuit': 'lm317', 'vout_v': 1.3}), str)


# 3. ค่าที่แม่แบบทำได้ห่างจากที่ขอมาก (PWM 100 kHz ได้ 28 kHz) ต้องไม่ออกแบบให้โหลด
def test_far_off_result_is_refused_with_closest_value():
    d = design.build({'circuit': '555_pwm', 'freq_hz': 100000})
    assert isinstance(d, str) and 'kHz' in d
    assert not isinstance(design.build({'circuit': '555_pwm', 'freq_hz': 30000}), str)  # คลาด ~6% ยังทำ


# 4. การออกแบบหลายครั้งต้องไม่ไล่บอร์ดที่อัปโหลดไว้ออกจากหน่วยความจำ
def test_design_builds_do_not_evict_uploaded_boards():
    key = web._save({'board': 'x'})
    for _ in range(web.KEEP_BOARDS + 5):
        assert client.post('/api/design/build', json={'spec': {'circuit': 'led'}}).status_code == 200
    assert web._load(key) == {'board': 'x'}


# 5. ข้อควรระวังทางไฟฟ้าที่ตัวคำนวณไม่ได้ตรวจ ต้องบอกในผลออกแบบ
def test_pwm_low_supply_warns_about_gate_voltage():
    assert 'เกต' in design.build({'circuit': '555_pwm', 'supply_v': 6}).picked.text
    assert 'เกต' not in design.build({'circuit': '555_pwm', 'supply_v': 12}).picked.text


def test_heat_notes_for_lm317_and_pwm():
    assert 'ฮีทซิงก์' in design.build({'circuit': 'lm317', 'vout_v': 5, 'vin_v': 12, 'load_a': 0.5}).picked.text
    assert 'ฮีทซิงก์' not in design.build({'circuit': 'lm317', 'vout_v': 5, 'vin_v': 9, 'load_a': 0.1}).picked.text
    assert 'ฮีทซิงก์' in design.build({'circuit': '555_pwm', 'supply_v': 12, 'load_a': 5}).picked.text
    assert 'ฮีทซิงก์' not in design.build({'circuit': '555_pwm', 'supply_v': 12, 'load_a': 1}).picked.text
