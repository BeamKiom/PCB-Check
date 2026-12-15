import pytest

from pcb_checker.easyeda import Pin
from pcb_checker.parts import LEVELS, Estimate, Table, estimate, estimate_board, pin_role, round_up
from dataset.synth import make_board

T = Table.load()


def test_round_up():
    assert [round_up(x) for x in (0.05, 0.3, 0.31, 1.5, 4, 12)] == [0.1, 0.3, 0.5, 2, 5, 10]
    assert LEVELS == (0.1, 0.3, 0.5, 1, 2, 3, 5, 10)


@pytest.mark.parametrize('value', ['L7805 (TO-220)', '7805CV', 'LM7805', 'MC7805', 'ua7805', 'L7812CV'])
def test_match_78xx(value):
    assert T.match(value).family == '78xx'


@pytest.mark.parametrize('value', ['AMS1117-3.3 SOT-223', 'AMS1117-5.0', 'ams1117'])
def test_match_with_package_words(value):
    assert T.match(value).family == 'AMS1117'


@pytest.mark.parametrize('value', ['10k', '100nF', 'TL072', '', 'L78L33'])
def test_no_false_match(value):
    part = T.match(value)
    assert part is None or part.family != '78xx'


def test_hide_test_only():
    assert T.match('MC7805').family == '78xx'
    assert Table.load(hide_test_only=True).match('MC7805') is None
    assert Table.load(hide_test_only=True).match('LM7805').family == '78xx'


def test_every_family_has_source_and_test_names_match():
    for p in T.parts:
        assert p.source and p.amps > 0
        for name in p.names + p.test_only:
            assert T.match(name) is p, name


def test_synth_values_are_known():
    """ชื่อรุ่นที่ dataset/synth.py ใช้ ต้องเป็นอุปกรณ์ในตาราง ยกเว้นอุปกรณ์ทั่วไปที่ไม่เกี่ยวกับกระแส"""
    import random
    plain = {'R', 'C', 'L', 'X', 'SW', 'Q', 'J', 'P', 'CN', 'D'}
    for seed in range(40):
        for _, pins, _ in make_board(random.Random(seed)):
            for ref, _, value in pins:
                if ref.rstrip('0123456789') not in plain and not value.upper().startswith(('LM358', 'NE555', 'MPU6050', 'SSD1306', 'RPI',
                                                                                     'CH340', 'ATMEGA', 'STM32', 'HDR', 'PH-', 'XH-',
                                                                                     'KF301', 'WJ2EDG', 'AC IN', 'SWD')):
                    assert T.match(value), (ref, value)


def test_regulator_out_is_source_in_is_sink():
    out = [Pin('U2', '3', 'LM7805'), Pin('C2', '1', '100nF')]
    inp = [Pin('U2', '1', 'LM7805'), Pin('C1', '1', '470uF')]
    assert estimate(out, T) == Estimate(2, ('U2',))
    assert estimate(inp, T) == Estimate(2, ('U2',))


def test_pin_name_wins_over_number():
    assert pin_role(T.match('LM7805'), Pin('U2', '1', 'LM7805', func='VO')) == 'out'


def test_several_sources_take_max():
    """มีชิปที่ไม่รู้จัก (U5) จึงใช้ค่าที่แหล่งจ่ายทนได้ และเลือกตัวที่สูงสุด"""
    pins = [Pin('J1', '1', 'DC-005'), Pin('BT1', '1', '18650'), Pin('U2', '1', 'LM7805'), Pin('U5', '1', 'STM32F103C8T6')]
    assert estimate(pins, T).amps == max(round_up(T.match('DC-005').amps), round_up(T.match('18650').amps))


def test_loads_add_up_when_no_source():
    pins = [Pin('U3', '4', 'L298N'), Pin('K1', '1', 'SRD-05VDC-SL-C')]
    want = round_up(T.match('L298N').amps + T.match('SRD-05VDC-SL-C').amps)
    assert estimate(pins, T) == Estimate(want, ('K1', 'U3'))


def test_unknown_parts_give_none():
    assert estimate([Pin('U1', '5', 'TL072'), Pin('R1', '1', '10k')], T) is None


def test_unknown_regulator_pin_is_skipped():
    assert estimate([Pin('U9', '7', 'LM7805')], T) is None


def test_fuse_amps_from_value():
    assert estimate([Pin('F1', '2', '2A Fuse')], T) == Estimate(2, ('F1',))


def test_part_counted_once_per_net():
    pins = [Pin('U5', '4', 'L298N'), Pin('U5', '4', 'L298N')]
    assert estimate(pins, T).amps == round_up(T.match('L298N').amps)


def test_terminal_block_is_not_a_current_source():
    assert estimate([Pin('J1', '1', 'KF301-2P'), Pin('C1', '1', '100uF')], T) is None


def test_pin_keeps_three_argument_form():
    assert Pin('U1', '1', 'X') == Pin('U1', '1', 'X', '')


def test_relay_contacts_are_not_coil_current():
    assert estimate([Pin('K1', '3', 'SRD-05VDC-SL-C'), Pin('J2', '2', 'KF301-3P')], T) is None


def test_every_datasheet_family_has_a_link():
    """ตระกูลที่มี datasheet ต้องมีลิงก์อ้างอิงจริง ตระกูลที่ไม่มี (LED, ฟิวส์, ตัวเก็บประจุ, LiPo) ต้องบอกเหตุผลใน source"""
    no_sheet = {'LED', 'Electrolytic cap', 'Fuse', 'LiPo'}
    for p in T.parts:
        if p.family in no_sheet:
            assert p.ref == '', p.family
        else:
            assert p.ref.startswith('https://'), p.family


def test_bridge_amps_follow_series_number():
    """GBU4xx = 4 A, GBU8xx = 8 A ตาม datasheet ไม่ใช่ 8 A ทั้งตระกูล"""
    bridge = T.match('GBU406')
    assert bridge.amps_for('GBU406') == 4
    assert bridge.amps_for('GBU808') == 8
    assert bridge.amps_for('KBU610') == 6
    assert bridge.amps_for('KBP005') == 1.5


def test_drv8833_tssop_is_weaker_than_htssop():
    """DRV8833PW (TSSOP) 0.5 A ต่อช่อง ส่วน PWP (HTSSOP) 1.5 A ต่อช่อง"""
    drv = T.match('DRV8833PW')
    assert drv.amps_for('DRV8833PW') == 1
    assert drv.amps_for('DRV8833PWP') == 3


# กติกาแบบผสม: รู้จักโหลดครบ ใช้ผลรวมโหลด (ไม่เกินแหล่งจ่าย) มีตัวที่ไม่รู้จัก ใช้ค่าที่แหล่งจ่ายทนได้
USB = Pin('USB1', 'A4', 'USB-C 16P')


def test_known_loads_cap_the_source():
    pins = [USB, Pin('U1', '2', 'ESP32-WROOM-32'), Pin('C1', '1', '10uF')]
    assert estimate(pins, T) == Estimate(0.5, ('U1',))


def test_loads_above_source_use_source():
    pins = [Pin('J1', '1', 'DC-005'), Pin('U3', '4', 'L298N')]
    assert estimate(pins, T) == Estimate(3, ('J1',))


def test_unknown_chip_falls_back_to_source():
    pins = [USB, Pin('U1', '2', 'ESP32-WROOM-32'), Pin('U2', '1', 'STM32F103C8T6')]
    assert estimate(pins, T) == Estimate(3, ('USB1',))


def test_connector_not_in_table_counts_as_unknown_load():
    """ขั้วต่ออาจส่งไฟออกนอกบอร์ด ไม่รู้ว่ากินเท่าไหร่"""
    pins = [USB, Pin('U1', '2', 'ESP32-WROOM-32'), Pin('J2', '1', 'KF301-2P')]
    assert estimate(pins, T) == Estimate(3, ('USB1',))


def test_passives_and_transistors_are_not_unknown():
    pins = [USB, Pin('U1', '2', 'ESP32-WROOM-32'), Pin('Q1', '3', 'S8050'), Pin('D1', '1', 'SS34'),
            Pin('R1', '1', '10k'), Pin('LED1', '1', 'LED')]
    assert estimate(pins, T).amps == 0.5


def test_hidden_pins_fall_back_to_source():
    pins = [USB, Pin('U1', '2', 'ESP32-WROOM-32')]
    assert estimate(pins, T, complete=False) == Estimate(3, ('USB1',))


VBUS = [USB, Pin('U2', '3', 'AMS1117-3.3'), Pin('C1', '1', '10uF')]
V33 = [Pin('U2', '2', 'AMS1117-3.3'), Pin('U1', '2', 'ESP32-WROOM-32'), Pin('C2', '1', '10uF')]


def test_board_follows_regulator_to_its_load():
    """USB-C -> AMS1117 -> ESP32: ทั้งสองเส้นได้ 0.5 A ไม่ใช่ 3 A กับ 1 A"""
    got = estimate_board({'VBUS': VBUS, '3V3': V33}, T)
    assert got['3V3'] == Estimate(0.5, ('U1',))
    assert got['VBUS'] == Estimate(0.5, ('U2',))


def test_board_regulator_with_unknown_load_uses_its_rating():
    v33 = V33 + [Pin('U5', '1', 'STM32F103C8T6')]
    got = estimate_board({'VBUS': VBUS, '3V3': v33}, T)
    assert got['3V3'] == Estimate(1, ('U2',))
    assert got['VBUS'] == Estimate(1, ('U2',))


def test_board_follows_a_chain_of_regulators():
    vin = [Pin('J1', '1', 'DC-005'), Pin('U3', '1', 'LM2596S-5.0')]
    v5 = [Pin('U3', '2', 'LM2596S-5.0'), Pin('U2', '3', 'AMS1117-3.3'), Pin('L1', '1', '33uH')]
    got = estimate_board({'VIN': vin, '5V': v5, '3V3': V33}, T)
    assert got['VIN'].amps == got['5V'].amps == got['3V3'].amps == 0.5
