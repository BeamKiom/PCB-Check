"""ปัญหาที่เจอจากบอร์ดวิชาเรียนของผู้ใช้ (KiCad, 17 ธ.ค.)"""
import json

import pytest

from pcb_checker import interpret
from pcb_checker.board import Board
from pcb_checker.circuits import CircuitTable
from pcb_checker.easyeda import DesignReadError, Design, _offset
from pcb_checker.keywords import keyword_rule
from pcb_checker.kicad import part_value
from pcb_checker.parts import Table


def test_unconnected_nets_are_not_sent_to_model(monkeypatch):
    sent = []

    def fake(messages, timeout=60):
        sent.append(messages[-1]['content'])
        return json.dumps({'1': 'ground', '2': 'power'})
    monkeypatch.setattr(interpret, 'ask', fake)
    nets = [('GNDREF', [('U1', '1', 'X')]), ('unconnected-(RV1-Pad1)', [('RV1', '1', '5K')]),
            ('Net-(J2-Pin_1)', [('J2', '1', 'output')])]
    roles, by_model = interpret.net_roles(nets)
    assert roles == ['ground', 'signal', 'power'] and by_model == 2
    assert 'unconnected' not in sent[0]


def test_one_odd_answer_falls_back_only_for_that_net(monkeypatch):
    monkeypatch.setattr(interpret, 'ask', lambda m, timeout=60: json.dumps({'1': 'power', '2': 'maybe'}))
    roles, by_model = interpret.net_roles([('Net-(D1-+)', []), ('VCC_5V', [])])
    assert roles == ['power', keyword_rule('VCC_5V')] and by_model == 1


def test_kicad_value_with_package_suffix_matches():
    assert CircuitTable.load().match('LM317_TO-220')['family'] == 'LM317'
    assert Table.load().match(part_value('LM7805_TO-220')) is not None
    assert part_value('SANYOU_SRD_Form_C') == 'SANYOU_SRD_Form_C' and part_value('R_US') == 'R_US'


def test_design_without_pads_says_so():
    with pytest.raises(DesignReadError, match='ไม่มีอุปกรณ์') as e:
        _offset(Board([], []), Design())
    assert '.json' not in str(e.value)


def test_gnd_named_net_stays_ground_even_if_model_says_power(monkeypatch):
    monkeypatch.setattr(interpret, 'ask', lambda m, timeout=60: json.dumps({'1': 'power', '2': 'power'}))
    roles, _ = interpret.net_roles([('GNDREF', []), ('Net-(J3-Pin_2)', [])])
    assert roles == ['ground', 'power']


# ---------- ข้อ 3: 555 และ LM317 ที่มีตัวต้านทานปรับค่า (ค่าจากบอร์ดจริงของผู้ใช้) ----------
from test_circuits import board, found  # noqa: E402

NE555 = {'1': ('GND', 'GND'), '2': ('THR', 'TR'), '3': ('OUT', 'Q'), '4': ('VCC', 'R'), '5': ('CV', 'CV'),
         '6': ('THR', 'THR'), '7': ('DIS', 'DIS'), '8': ('VCC', 'VCC')}


def test_555_with_pot_in_series_gives_frequency_range():
    """บอร์ด amplifier: Rb = R2 4.3k + RV1 0–100k, C เขียนเป็นรหัส C103"""
    nets, roles = board(('U1', 'NE555P', NE555), ('R1', '1k ohm 1w', {'1': 'VCC', '2': 'DIS'}),
                        ('RV1', '100k ohm', {'1': 'MID', '2': 'DIS', '3': 'unconnected-(RV1-Pad3)'}),
                        ('R2', '4.3k ohm 1w', {'1': 'MID', '2': 'THR'}), ('C1', 'C103 (0.01 uF)', {'1': 'THR', '2': 'GND'}))
    f = found(nets, roles, 'U1')
    assert f.calc is not None, f.note
    assert '687 Hz' in f.calc.text and '15 kHz' in f.calc.text and 'RV1' in f.calc.text
    assert {'R1', 'R2', 'RV1', 'C1'} <= set(f.parts)


def test_555_pwm_with_diodes_and_pot():
    """บอร์ด motor: ชาร์จผ่าน D1 คายผ่าน D2 แกนกลาง RV1 ต่อ THR ความถี่คงที่ ปรับ duty ได้"""
    nets, roles = board(('U1', 'NE555P', NE555), ('R1', '4.7K', {'1': 'VCC', '2': 'DIS'}),
                        ('D1', '1N4148', {'2': ('DIS', 'A'), '1': ('N1', 'K')}),
                        ('D2', '1N4148', {'1': ('DIS', 'K'), '2': ('N2', 'A')}),
                        ('RV1', 'R 50K', {'3': 'N1', '1': 'N2', '2': 'THR'}), ('C1', '1nF', {'1': 'THR', '2': 'GND'}))
    f = found(nets, roles, 'U1')
    assert f.calc is not None, f.note
    assert 'PWM' in f.name and '26.3 kHz' in f.calc.text and '9%' in f.calc.text
    assert f.calc.value == pytest.approx(1.44 / (54700 * 1e-9), rel=1e-3)


def test_lm317_with_rheostat_gives_voltage_range():
    """บอร์ด power_15v: R2 200 Ω (OUT–ADJ), RV1 5K ต่อแบบปรับค่า (ADJ–GND)"""
    nets, roles = board(('U1', 'LM317', {'1': ('ADJ', 'ADJ'), '2': ('OUT', 'VO'), '3': ('IN', 'VI')}),
                        ('R2', '200 ohm 1W', {'1': 'OUT', '2': 'ADJ'}),
                        ('RV1', '5K', {'3': 'ADJ', '2': 'GND', '1': 'unconnected-(RV1-Pad1)'}))
    f = found(nets, roles, 'U1')
    assert f.calc is not None, f.note
    assert '1.25' in f.calc.text and '32.5 V' in f.calc.text


# ---------- ข้อ 4: อัตราขยายออปแอมป์ ----------
def _lm358(ref, a, b=None):
    """a, b: (ขาออก, ขา -, ขา +) ของชุด A และ B ชุดที่ไม่ใช้ปล่อยเป็น unconnected"""
    b = b or tuple(f'unconnected-({ref}-Pad{n})' for n in (7, 6, 5))
    pins = {'1': (a[0], ''), '2': (a[1], '-'), '3': (a[2], '+'), '4': ('GND', 'V-'), '8': ('V12', 'V+'),
            '7': (b[0], ''), '6': (b[1], '-'), '5': (b[2], '+')}
    return ref, 'LM358', pins


def test_noninverting_opamp_with_pot_gives_gain_range():
    """บอร์ด amplifier U2: R3 1k ลงกราวด์ RV2 10k ป้อนกลับ → 1–11 เท่า"""
    nets, roles = board(_lm358('U2', ('OUTA', 'INV', 'Q')), ('R3', '1k ohm 1w', {'1': 'GND', '2': 'INV'}),
                        ('RV2', '10k ohm', {'1': 'INV', '2': 'OUTA', '3': 'unconnected-(RV2-Pad3)'}))
    f = found(nets, roles, 'U2')
    assert f.calc is not None, f.note
    assert 'ไม่กลับเฟส' in f.calc.text and '1–11 เท่า' in f.calc.text and {'R3', 'RV2'} <= set(f.parts)


def test_follower_and_soil_amplifier():
    nets, roles = board(_lm358('U3', ('BUZ', 'BUZ', 'SIG')))
    assert 'บัฟเฟอร์' in found(nets, roles, 'U3').calc.text
    nets, roles = board(_lm358('U1', ('OUT', 'INV', 'SENSOR')), ('R1', '10k ohm', {'1': 'INV', '2': 'GND'}),
                        ('RV2', 'R Trim 5k', {'1': 'INV', '2': 'OUT'}))
    assert '1–1.5 เท่า' in found(nets, roles, 'U1').calc.text


def test_opamp_without_feedback_is_a_comparator():
    nets, roles = board(_lm358('U1', ('OUT', 'REF', 'SENSOR')), ('R1', '10k', {'1': 'V12', '2': 'REF'}),
                        ('R2', '10k', {'1': 'REF', '2': 'GND'}))
    f = found(nets, roles, 'U1')
    assert 'เปรียบเทียบ' in f.name and 'เปรียบเทียบ' in f.calc.text


# ---------- ข้อ 5: ขดลวดรีเลย์ไม่มีไดโอดกันไฟย้อน (บอร์ด motor) ----------
from pcb_checker.wiring import check_wiring  # noqa: E402

RELAY = {'1': 'MOTOR', '2': 'SW_C', '3': 'DRAIN', '4': 'VCC', '5': 'GND'}


def test_relay_coil_without_diode_is_flagged():
    nets, roles = board(('K1', 'SANYOU_SRD_Form_C', RELAY))
    advice, _ = check_wiring(nets, roles, Table.load(), {'K1': (0, 0, 1, 1)})
    (a,) = [a for a in advice if a.rule == 'relay_diode']
    assert a.refs == ('K1',) and 'ไดโอด' in a.text and a.boxes


def test_relay_coil_with_diode_is_fine():
    nets, roles = board(('K1', 'SRD-12VDC-SL-C', RELAY), ('D5', '1N4148', {'1': ('SW_C', 'K'), '2': ('GND', 'A')}))
    advice, _ = check_wiring(nets, roles, Table.load(), {})
    assert not [a for a in advice if a.rule == 'relay_diode']
