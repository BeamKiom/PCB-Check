import pytest

from pcb_checker.circuits import CircuitTable, board_line, find_circuits
from pcb_checker.easyeda import Pin

TABLE = CircuitTable.load()


def board(*parts, grounds=('GND',)):
    """parts: (ref, value, {ขา: ชื่อเส้น}) หรือ (ref, value, {ขา: (ชื่อเส้น, ชื่อขา)})"""
    nets = {}
    for ref, value, pins in parts:
        for number, net in pins.items():
            net, func = net if isinstance(net, tuple) else (net, '')
            nets.setdefault(net, []).append(Pin(ref, number, value, func))
    roles = {n: 'ground' if n in grounds else 'power' for n in nets}
    return nets, roles


def found(nets, roles, ref):
    return next(f for f in find_circuits(nets, roles, TABLE) if f.ref == ref)


def test_lm7805_fixed_matches_rail():
    f = found(*board(('U2', 'LM7805CT', {'1': 'VIN', '2': 'GND', '3': '+5V'})), 'U2')
    assert f.kind == 'power_linear'
    assert f.calc.value == pytest.approx(5)
    assert f.calc.ok is True


def test_lm317_formula_and_fail():
    nets, roles = board(('U1', 'LM317T', {'1': 'ADJ', '2': '+3V3', '3': 'VIN'}),
                        ('R1', '240', {'1': '+3V3', '2': 'ADJ'}), ('R2', '720', {'1': 'ADJ', '2': 'GND'}))
    f = found(nets, roles, 'U1')
    assert f.calc.value == pytest.approx(5.0)
    assert f.calc.ok is False
    assert '390' in f.calc.fix
    assert set(f.parts) >= {'R1', 'R2'}


def test_lm317_pin_names_win_over_numbers():
    nets, roles = board(('U1', 'LM317', {'3': ('ADJ', 'ADJ'), '1': ('OUT5', 'VO'), '2': ('VIN', 'VI')}),
                        ('R1', '240', {'1': 'OUT5', '2': 'ADJ'}), ('R2', '720', {'1': 'ADJ', '2': 'GND'}))
    assert found(nets, roles, 'U1').calc.value == pytest.approx(5.0)


def test_buck_feedback_divider():
    nets, roles = board(('U3', 'LM2596S-ADJ', {'1': 'VIN', '2': 'SW', '3': 'GND', '4': 'FB'}),
                        ('R5', '10k', {'1': '+5V', '2': 'FB'}), ('R6', '3.3k', {'1': 'FB', '2': 'GND'}))
    f = found(nets, roles, 'U3')
    assert f.kind == 'power_buck'
    assert f.calc.value == pytest.approx(1.23 * (1 + 10 / 3.3), rel=1e-3)
    assert f.calc.ok is True


def test_ne555_astable():
    nets, roles = board(('U3', 'NE555P', {'1': 'GND', '2': 'THR', '6': 'THR', '7': 'DIS', '8': '+5V', '4': '+5V', '3': 'OUT'}),
                        ('R1', '1k', {'1': '+5V', '2': 'DIS'}), ('R2', '7.5k', {'1': 'DIS', '2': 'THR'}),
                        ('C3', '1nF', {'1': 'THR', '2': 'GND'}))
    f = found(nets, roles, 'U3')
    assert f.kind == 'timer'
    assert f.calc.value == pytest.approx(1.44 / (16000 * 1e-9), rel=1e-3)
    assert '53%' in f.calc.text
    assert f.calc.ok is None


def test_ne555_monostable():
    nets, roles = board(('U3', 'NE555', {'1': 'GND', '2': 'TRIG', '6': 'TD', '7': 'TD', '8': '+5V', '3': 'OUT'}),
                        ('R1', '100k', {'1': '+5V', '2': 'TD'}), ('C1', '10uF', {'1': 'TD', '2': 'GND'}))
    assert found(nets, roles, 'U3').calc.value == pytest.approx(1.1)


def test_ne555_missing_cap_note():
    nets, roles = board(('U3', 'NE555', {'1': 'GND', '2': 'THR', '6': 'THR', '7': 'DIS', '8': '+5V'}),
                        ('R1', '1k', {'1': '+5V', '2': 'DIS'}), ('R2', '7.5k', {'1': 'DIS', '2': 'THR'}))
    f = found(nets, roles, 'U3')
    assert f.calc is None
    assert f.note


def test_unreadable_value_no_guess():
    nets, roles = board(('U1', 'LM317', {'1': 'ADJ', '2': 'OUT', '3': 'VIN'}),
                        ('R1', 'DNP', {'1': 'OUT', '2': 'ADJ'}), ('R2', '720', {'1': 'ADJ', '2': 'GND'}))
    f = found(nets, roles, 'U1')
    assert f.calc is None
    assert 'R1' in f.note


def test_tp4056_charge_current():
    nets, roles = board(('U5', 'TP4056', {'2': 'PROG', '3': 'GND', '4': '+5V', '5': 'BAT'}),
                        ('R9', '1.2k', {'1': 'PROG', '2': 'GND'}))
    f = found(nets, roles, 'U5')
    assert f.kind == 'charger'
    assert f.calc.value == pytest.approx(1.0)


def test_bridge_rectifier():
    nets, roles = board(('U1', 'GBU4D', {'1': 'GND', '2': 'AC1', '3': 'AC2', '4': 'VDC'}))
    f = found(nets, roles, 'U1')
    assert f.kind == 'rectifier'
    assert f.calc is None


def test_led_current():
    nets, roles = board(('LED1', 'RED', {'2': 'LA', '1': 'GND'}), ('R4', '330', {'1': '+5V', '2': 'LA'}))
    f = found(nets, roles, 'LED1')
    assert f.kind == 'led'
    assert f.calc.value == pytest.approx(3 / 330)


def test_unknown_ic_not_listed():
    nets, roles = board(('U9', 'XYZ123', {'1': 'GND', '2': '+5V'}))
    assert find_circuits(nets, roles, TABLE) == []


def test_hide_test_only():
    hidden = CircuitTable.load(hide_test_only=True)
    name = next(n for e in hidden.entries for n in e.get('test_only', []))
    assert hidden.match(name) is None
    assert TABLE.match(name) is not None


def test_board_line():
    nets, roles = board(('U1', 'GBU4D', {'1': 'GND', '4': 'VDC'}), ('U2', 'LM7805', {'1': 'VDC', '2': 'GND', '3': '+5V'}))
    line = board_line(find_circuits(nets, roles, TABLE))
    assert line.startswith('บอร์ดนี้มี: ')
    assert 'วงจรเรียงกระแส' in line
    assert board_line([]) == 'ไม่พบวงจรที่รู้จักบนบอร์ดนี้'


def test_limits_has_volt_tolerance():
    from pcb_checker.rules import Limits
    assert Limits.load().volt_tolerance == 0.05


def test_led_pin_numbers_reversed():
    """บาง footprint ขา 2 เป็นแคโทด: ขาที่ลงกราวด์ถือเป็นแคโทดเสมอ"""
    nets, roles = board(('LED6', 'ORH-G35A', {'1': 'LA', '2': 'GND'}), ('R12', '2.4K', {'1': 'LA', '2': '3V3'}))
    f = found(nets, roles, 'LED6')
    assert f.calc.value == pytest.approx(1.3 / 2400)


def test_ne555_zero_cap_gives_note_not_crash():
    nets, roles = board(('U3', 'NE555', {'1': 'GND', '2': 'THR', '6': 'THR', '7': 'DIS', '8': '+5V'}),
                        ('R1', '1k', {'1': '+5V', '2': 'DIS'}), ('R2', '7.5k', {'1': 'DIS', '2': 'THR'}),
                        ('C3', '0uF', {'1': 'THR', '2': 'GND'}))
    f = found(nets, roles, 'U3')
    assert f.calc is None and f.note


def test_ne555_monostable_zero_r_gives_note_not_crash():
    nets, roles = board(('U3', 'NE555', {'1': 'GND', '2': 'TRIG', '6': 'TD', '7': 'TD', '8': '+5V'}),
                        ('R1', '0R', {'1': '+5V', '2': 'TD'}), ('C1', '10uF', {'1': 'TD', '2': 'GND'}))
    f = found(nets, roles, 'U3')
    assert f.calc is None and f.note


def test_model_led_driver_is_not_counted_as_indicator_led():
    from pcb_checker.circuits import Found
    leds = [Found('D1', 'LED', 'led', 'ไฟแสดงสถานะ LED', by='table'),
            Found('U5', 'MAX7219', 'led', 'วงจรขับ LED', by='model')]
    line = board_line(leds)
    assert 'LED 1 ดวง' in line and 'U5 MAX7219' in line


def test_fixed_ams1117_with_space_is_not_adjustable():
    nets, roles = board(('U1', 'AMS1117 3.3', {'1': 'GND', '2': '+3V3', '3': '+5V'}))
    f = found(nets, roles, 'U1')
    assert f.name == 'ภาคจ่ายไฟแบบเชิงเส้น'
    assert f.calc.value == pytest.approx(3.3)
