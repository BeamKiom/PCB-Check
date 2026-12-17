from pcb_checker import design, interpret
from pcb_checker.llm_format import design_answer, design_messages, parse_design


def test_falls_back_to_rules_without_model(monkeypatch):
    monkeypatch.setattr(interpret, 'ask', lambda m, timeout=60: None)
    spec, by = design.parse('ไฟกะพริบ 2 ครั้งต่อวินาที ใช้ถ่าน 9V')
    assert by == 'rules' and spec['circuit'] == '555_astable'


def test_uses_model_answer(monkeypatch):
    monkeypatch.setattr(interpret, 'ask', lambda m, timeout=60: '{"circuit": "led", "supply_v": 5, "led_a": null, "color": null}')
    assert design.parse('อะไรก็ได้') == ({'circuit': 'led', 'supply_v': 5, 'led_a': None, 'color': None}, 'model')


def test_model_garbage_falls_back(monkeypatch):
    monkeypatch.setattr(interpret, 'ask', lambda m, timeout=60: 'ไม่ทราบครับ')
    assert design.parse('ตั้งเวลา 10 วินาที')[1] == 'rules'


def test_model_answer_in_wrong_shape_falls_back(monkeypatch):
    """โมเดลรุ่นที่ยังไม่ได้เทรนงานนี้อาจตอบ JSON ของงานอื่น: ชื่อวงจรแปลกหรือช่องเกิน ใช้กฎแทน"""
    monkeypatch.setattr(interpret, 'ask', lambda m, timeout=60: '{"circuit": "timer", "kind": "timer"}')
    spec, by = design.parse('ตั้งเวลา 10 วินาที')
    assert by == 'rules' and spec['circuit'] == '555_monostable'


def test_model_unknown_is_kept(monkeypatch):
    monkeypatch.setattr(interpret, 'ask', lambda m, timeout=60: '{"circuit": "unknown"}')
    assert design.parse('ทำวงจรวิทยุ FM') == ({'circuit': 'unknown'}, 'model')


def test_build_end_to_end():
    d = design.build({'circuit': '555_astable', 'freq_hz': 2, 'supply_v': 9})
    assert d.verified.ok and '<svg' in d.svg and 'duty' in d.guessed and d.steps


def test_build_refuses_bad_spec_in_thai():
    assert isinstance(design.build({'circuit': 'lm317', 'vout_v': 20, 'vin_v': 12}), str)


def test_design_answer_round_trip():
    s = {'circuit': 'lm317', 'vout_v': 5, 'vout_min_v': None, 'vout_max_v': None, 'vin_v': 12, 'load_a': None}
    assert parse_design(design_answer(s)) == s


def test_think_block_is_dropped_and_prompt_names_all_circuits():
    assert parse_design('<think>x {"a":1}</think>{"circuit": "led"}') == {'circuit': 'led'}
    text = design_messages('x')[0]['content']
    assert all(c in text for c in ('555_astable', '555_monostable', '555_pwm', 'lm317', 'opamp_noninv', 'led', 'unknown'))


def test_prompt_fields_match_spec_fields():
    from pcb_checker.design.spec import CIRCUITS
    from pcb_checker.llm_format import DESIGN_FIELDS
    assert DESIGN_FIELDS == {k: v['fields'] for k, v in CIRCUITS.items()}
