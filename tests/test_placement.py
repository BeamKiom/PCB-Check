from pcb_checker.circuits import CircuitTable
from pcb_checker.easyeda import Pin
from pcb_checker.placement import check_placement

TABLE = CircuitTable.load()


def board(*pins, grounds=('GND',)):
    """pins: (ref, ขา, value, เส้น, (x, y) หรือ None)"""
    nets = {}
    for ref, number, value, net, at in pins:
        nets.setdefault(net, []).append(Pin(ref, number, value, at=at))
    return nets, {n: 'ground' if n in grounds else 'power' for n in nets}


def ic(x=0, y=0, extra=()):
    return [('U3', '8', 'ATMEGA328P', '+5V', (x, y)), ('U3', '1', 'ATMEGA328P', 'GND', (x, y - 5)), *extra]


def cap(ref, x, y, net='+5V'):
    return [(ref, '1', '100nF', net, (x, y)), (ref, '2', '100nF', 'GND', (x + 2, y))]


def run(*pins):
    nets, roles = board(*pins)
    return check_placement(nets, roles, TABLE, good=5, ok=10, switch_ok=10)


def test_close_cap_passes():
    advice, passed, skipped = run(*ic(), *cap('C1', 3, 0))
    assert advice == [] and passed == 1


def test_ok_cap_passes():
    advice, passed, _ = run(*ic(), *cap('C1', 8, 0))
    assert advice == [] and passed == 1


def test_far_cap_warns():
    advice, passed, _ = run(*ic(), *cap('C5', 14, 0))
    assert passed == 0
    assert len(advice) == 1
    a = advice[0]
    assert a.rule == 'placement' and set(a.refs) == {'C5', 'U3'}
    assert '14 mm' in a.text and '10 mm' in a.text
    assert len(a.boxes) == 2


def test_nearest_cap_used():
    advice, passed, _ = run(*ic(), *cap('C1', 3, 0), *cap('C2', 20, 0))
    assert advice == [] and passed == 1


def test_ic_with_two_power_pins():
    advice, passed, _ = run(*ic(extra=[('U3', '20', 'ATMEGA328P', '+5V', (30, 0))]), *cap('C1', 3, 0))
    assert advice == [] and passed == 1


def test_pin_without_position_skipped():
    advice, passed, skipped = run(('U3', '8', 'ATMEGA328P', '+5V', None), ('U3', '1', 'ATMEGA328P', 'GND', None),
                                  *cap('C1', 3, 0))
    assert advice == [] and passed == 0
    assert skipped


def test_net_without_cap_not_checked():
    advice, passed, skipped = run(*ic())
    assert advice == [] and passed == 0


def test_buck_diode_far():
    pins = [('U1', '1', 'LM2596S-ADJ', 'VIN', (0, 0)), ('U1', '2', 'LM2596S-ADJ', 'SW', (2, 0)),
            ('U1', '3', 'LM2596S-ADJ', 'GND', (4, 0)), ('D1', '1', 'SS34', 'SW', (17, 0)), ('D1', '2', 'SS34', 'GND', (17, 4)),
            ('L1', '1', '33uH', 'SW', (5, 0)), ('L1', '2', '33uH', '+5V', (9, 0))]
    advice, passed, _ = run(*pins)
    assert [a.refs for a in advice if 'D1' in a.refs]
    assert not [a for a in advice if 'L1' in a.refs]


def test_limits_have_placement_values():
    from pcb_checker.rules import Limits
    limits = Limits.load()
    assert (limits.place_good_mm, limits.place_ok_mm, limits.place_switch_mm) == (5, 15, 10)


def test_switch_parts_use_stricter_limit():
    pins = [('U1', '2', 'LM2596S-ADJ', 'SW', (0, 0)), ('U1', '3', 'LM2596S-ADJ', 'GND', (2, 0)),
            ('D1', '1', 'SS34', 'SW', (12, 0)), ('D1', '2', 'SS34', 'GND', (12, 4))]
    nets, roles = board(*pins)
    advice, _, _ = check_placement(nets, roles, TABLE, good=5, ok=15, switch_ok=10)
    assert advice and '10 mm' in advice[0].text
    advice, _, _ = run(*ic(), *cap('C1', 12, 0))
    assert advice
    nets, roles = board(*ic(), *cap('C1', 12, 0))
    assert check_placement(nets, roles, TABLE, ok=15)[0] == []
