from pcb_checker.easyeda import Pin as P
from pcb_checker.parts import Table
from pcb_checker.wiring import check_wiring

T = Table.load()
GOOD = {'VIN': [P('J1', '1', 'DC-005'), P('U2', '1', 'LM7805'), P('C1', '1', '470uF')],
        '+5V': [P('U2', '3', 'LM7805'), P('C2', '1', '100nF'), P('R1', '1', '1k')],
        'LED_A': [P('R1', '2', '1k'), P('D1', '2', 'LED-RED')],
        'GND': [P('J1', '2', 'DC-005'), P('U2', '2', 'LM7805'), P('C1', '2', '470uF'), P('C2', '2', '100nF'), P('D1', '1', 'LED-RED')]}
ROLES = {'VIN': 'power', '+5V': 'power', 'LED_A': 'signal', 'GND': 'ground'}


def test_good_board_has_no_advice():
    assert check_wiring(GOOD, ROLES, T, {})[0] == []


def test_missing_output_cap():
    bad = {**GOOD, '+5V': [p for p in GOOD['+5V'] if p.ref != 'C2']}
    advice = check_wiring(bad, ROLES, T, {'U2': (1, 2, 3, 4)})[0]
    assert [(a.rule, a.refs) for a in advice] == [('reg_caps', ('U2',))]
    assert advice[0].text == 'U2 (LM7805) ไม่มีตัวเก็บประจุลงกราวด์ที่ขาออก datasheet แนะนำให้ใส่'
    assert advice[0].boxes == [(1, 2, 3, 4)]


def test_cap_to_another_rail_does_not_count():
    bad = {**GOOD, 'GND': [p for p in GOOD['GND'] if p.ref != 'C1'], 'VIN': GOOD['VIN'] + [P('C1', '2', '470uF')]}
    assert [a.rule for a in check_wiring(bad, ROLES, T, {})[0]] == ['reg_caps']


def test_regulator_gnd_not_on_ground():
    bad = {k: [p for p in v if not (p.ref == 'U2' and p.number == '2')] for k, v in GOOD.items()} | {'X': [P('U2', '2', 'LM7805')]}
    assert 'reg_pins' in [a.rule for a in check_wiring(bad, ROLES | {'X': 'signal'}, T, {})[0]]


def test_regulator_in_and_out_shorted():
    bad = {**GOOD, 'VIN': GOOD['VIN'] + GOOD['+5V']}
    del bad['+5V']
    assert 'reg_pins' in [a.rule for a in check_wiring(bad, ROLES, T, {})[0]]


def test_led_straight_to_rail():
    bad = {**GOOD, '+5V': GOOD['+5V'] + [P('D1', '2', 'LED-RED')]}
    del bad['LED_A']
    assert 'led_no_r' in [a.rule for a in check_wiring(bad, ROLES, T, {})[0]]


def test_ws2812_is_not_led_rule():
    nets = {'+5V': [P('D5', '1', 'WS2812B')], 'GND': [P('D5', '3', 'WS2812B')]}
    assert check_wiring(nets, {'+5V': 'power', 'GND': 'ground'}, T, {})[0] == []


def test_reversed_polar_cap():
    nets = {'+12V': [P('C9', '2', '100uF/25V')], 'GND': [P('C9', '1', '100uF/25V')]}
    assert [a.rule for a in check_wiring(nets, {'+12V': 'power', 'GND': 'ground'}, T, {})[0]] == ['cap_polarity']
    ok = {'+12V': [P('C9', '1', '100uF/25V')], 'GND': [P('C9', '2', '100uF/25V')]}
    assert check_wiring(ok, {'+12V': 'power', 'GND': 'ground'}, T, {})[0] == []


def test_unknown_pin_is_skipped_not_warned():
    nets = {'VIN': [P('U9', '7', 'LM7805')], 'GND': []}
    advice, skipped = check_wiring(nets, {'VIN': 'power', 'GND': 'ground'}, T, {})
    assert advice == [] and any('U9' in s for s in skipped)


def test_rules_can_be_switched_off():
    bad = {**GOOD, '+5V': [p for p in GOOD['+5V'] if p.ref != 'C2']}
    assert check_wiring(bad, ROLES, T, {}, off=('reg_caps',))[0] == []


def test_design_keeps_part_boxes(tmp_path):
    import json
    from pcb_checker.easyeda import read_design
    pad = 'PAD~RECT~{x}~3000~10~20~1~VIN~{n}~0~~0~g~0~~Y'
    lib = '#@$'.join(['LIB~0~0~package`SOT`~0~~g~1', 'TEXT~P~0~0~1~0~0~3~~4~U1~M 0 0~~g',
                      pad.format(x=4000, n=1), pad.format(x=4020, n=2)])
    j = tmp_path / 'd.json'
    j.write_text(json.dumps({'head': {'docType': '3'}, 'shape': [lib]}), encoding='utf-8')
    x1, y1, x2, y2 = read_design(j).boxes['U1']
    assert (round(x1, 3), round(x2, 3)) == (round(3995 * .254, 3), round(4025 * .254, 3))
    assert round(y2 - y1, 3) == round(20 * .254, 3)


def test_led_on_pulled_up_status_net_is_fine():
    """LED ต่อกับขา power-good ที่มีตัวต้านทาน pull-up อยู่บนเส้นเดียวกัน (พบในบอร์ดจริง OpenFC)"""
    nets = {'1.8V_PG': [P('D8', '2', 'LED_1_Green', 'A_2'), P('R34', '2', '6.49k'), P('U12', '3', 'LP5912', 'PG_3')],
            'GND': [P('D8', '1', 'LED_1_Green', 'K_1')]}
    assert check_wiring(nets, {'1.8V_PG': 'power', 'GND': 'ground'}, T, {})[0] == []


def test_led_on_regulated_rail_with_other_resistors_still_warns():
    bad = {**GOOD, '+5V': GOOD['+5V'] + [P('D1', '2', 'LED-RED'), P('R9', '1', '10k')]}
    del bad['LED_A']
    assert 'led_no_r' in [a.rule for a in check_wiring(bad, ROLES, T, {})[0]]
