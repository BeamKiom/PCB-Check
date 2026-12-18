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


def _model_says(monkeypatch, **volts):
    spec = {'circuit': 'lm317', 'vout_v': None, 'vout_min_v': None, 'vout_max_v': None, 'vin_v': None, 'load_a': None} | volts
    monkeypatch.setattr(interpret, 'ask', lambda m, timeout=60: design_answer(spec))


def test_swapped_lm317_volts_follow_the_sentence(monkeypatch):
    """โมเดล v3 ตอบแบบนี้จริง (18 ธ.ค.): สลับไฟเข้ากับไฟออก หรือเอาไฟเข้าเป็นไฟออก"""
    _model_says(monkeypatch, vout_v=15, vin_v=9, load_a=1)
    spec, by = design.parse('แหล่งจ่าย 9V 1A จากอะแดปเตอร์ 15V')
    assert (spec['vout_v'], spec['vin_v'], spec['load_a'], by) == (9, 15, 1, 'checked')
    _model_says(monkeypatch, vout_v=12)
    spec, by = design.parse('แหล่งจ่าย 5V จากอะแดปเตอร์ 12V')
    assert (spec['vout_v'], spec['vin_v'], by) == (5, 12, 'checked')


def test_right_lm317_answer_is_untouched(monkeypatch):
    _model_says(monkeypatch, vout_v=5, vin_v=12)
    assert design.parse('แปลงไฟ 12V เป็น 5V')[1] == 'model'


def test_impossible_request_is_not_turned_around(monkeypatch):
    """ขอ 12V จากไฟ 5V ทำไม่ได้จริง ต้องบอกผู้ใช้ ไม่ใช่สลับให้เงียบ ๆ"""
    _model_says(monkeypatch, vout_v=12, vin_v=5)
    spec, by = design.parse('แหล่งจ่าย 12V จากอะแดปเตอร์ 5V')
    assert (spec['vout_v'], spec['vin_v'], by) == (12, 5, 'model')
    assert isinstance(design.build(spec), str)
