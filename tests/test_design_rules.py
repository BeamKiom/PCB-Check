import pytest

from pcb_checker.design.rules import parse_rules

CASES = [
    ('ไฟกะพริบ 2 ครั้งต่อวินาที ใช้ถ่าน 9V', {'circuit': '555_astable', 'freq_hz': 2, 'supply_v': 9}),
    ('วงจรกำเนิดความถี่ 1 kHz ไฟ 5 โวลต์', {'circuit': '555_astable', 'freq_hz': 1000, 'supply_v': 5}),
    ('กำเนิดความถี่ 2.2k Hz', {'circuit': '555_astable', 'freq_hz': 2200}),
    ('ตั้งเวลา 10 วินาที', {'circuit': '555_monostable', 'time_s': 10}),
    ('หน่วงเวลา 500 มิลลิวินาที ไฟ 12V', {'circuit': '555_monostable', 'time_s': 0.5, 'supply_v': 12}),
    ('ปรับความเร็วมอเตอร์ 12V 2A', {'circuit': '555_pwm', 'supply_v': 12, 'load_a': 2}),
    ('แหล่งจ่าย 5V จากอะแดปเตอร์ 12V', {'circuit': 'lm317', 'vout_v': 5, 'vin_v': 12}),
    ('ภาคจ่ายไฟปรับได้ 1.25 ถึง 12 โวลต์ จาก 15V', {'circuit': 'lm317', 'vout_min_v': 1.25, 'vout_max_v': 12, 'vin_v': 15}),
    ('ขยายสัญญาณเซนเซอร์ 20 เท่า', {'circuit': 'opamp_noninv', 'gain': 20}),
    ('ขยาย 1-11 เท่า ไฟ 12V', {'circuit': 'opamp_noninv', 'gain_min': 1, 'gain_max': 11, 'supply_v': 12}),
    ('ไฟ LED สีน้ำเงิน 20mA จาก 5V', {'circuit': 'led', 'color': 'blue', 'led_a': 0.02, 'supply_v': 5}),
    ('อยากได้ไฟ 3.3V จาก 5V', {'circuit': 'lm317', 'vout_v': 3.3, 'vin_v': 5}),
    ('ไฟกะพริบทุก 0.5 วินาที', {'circuit': '555_astable', 'freq_hz': 2}),
    ('ทำวงจรวิทยุ FM', {'circuit': 'unknown'}),
]


@pytest.mark.parametrize('text,want', CASES)
def test_rules(text, want):
    got = parse_rules(text)
    assert got['circuit'] == want['circuit']
    for k, v in want.items():
        if k != 'circuit':
            assert got[k] == (pytest.approx(v) if isinstance(v, (int, float)) else v), k


def test_unfound_fields_are_none():
    got = parse_rules('ตั้งเวลา 10 วินาที')
    assert got == {'circuit': '555_monostable', 'time_s': 10, 'supply_v': None}


def test_lm317_volts_are_read_only_when_the_sentence_is_clear():
    from pcb_checker.design.rules import lm317_volts
    out = lambda v, i: {'vout_v': v, 'vout_min_v': None, 'vout_max_v': None, 'vin_v': i}
    for text in ('แหล่งจ่าย 5V จากอะแดปเตอร์ 12V', 'แปลงไฟ 12V เป็น 5V', 'วงจรลดแรงดันจาก 12 โวลต์ เหลือ 5v กระแส 0.1 A',
                 'มีอะแดปเตอร์ 12V อยากได้ไฟ 5V', 'ทำregulator5V0.5Aไฟเข้า12V', 'ลดไฟ 12V ลงมาเหลือ 5V'):
        assert lm317_volts(text) == out(5, 12), text
    assert lm317_volts('ภาคจ่ายไฟปรับได้ 1.25 ถึง 12V ไฟเข้า 18V') == \
        {'vout_v': None, 'vout_min_v': 1.25, 'vout_max_v': 12, 'vin_v': 18}
    for text in ('วงจรจ่ายไฟคงที่ 5V', 'แหล่งจ่าย 5V 12V', 'ไฟออก 5V กับ 9V จาก 12V', 'ปรับได้จาก 3V ไฟเข้า 12V', ''):
        assert lm317_volts(text) is None, text


def test_lm317_volts_never_disagree_with_labelled_sentences():
    import json
    from pathlib import Path
    from pcb_checker.design.rules import lm317_volts
    read = 0
    for name in ('train', 'val', 'test_design', 'test_design_human'):
        for line in Path(__file__).parents[1].joinpath('data', f'{name}.jsonl').read_text(encoding='utf-8').splitlines():
            row = json.loads(line)
            if row.get('task') != 'design' or row['want']['circuit'] != 'lm317':
                continue
            got = lm317_volts(row['text'])
            if got:
                read += 1
                assert got == {k: row['want'].get(k) for k in got}, row['text']
    assert read > 150
