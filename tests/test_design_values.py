import pytest

from pcb_checker.design.spec import check_spec
from pcb_checker.design.values import pick
from pcb_checker.values import parse_value


def spec(**kw):
    c = check_spec(kw)
    assert c.problem is None, c.problem
    return c.spec


def test_led_rounds_resistor_up():
    p = pick(spec(circuit='led', supply_v=9, led_a=0.01, color='red'))
    assert p.values['R1'] == '820' and p.actual['led_a'] == pytest.approx(7 / 820)


def test_lm317_fixed():
    p = pick(spec(circuit='lm317', vout_v=5, vin_v=12))
    assert p.values['R1'] == '240' and p.values['R2'] == '680'
    assert p.actual['vout_v'] == pytest.approx(1.25 * (1 + 680 / 240))


def test_lm317_range_covers_request():
    p = pick(spec(circuit='lm317', vout_min_v=1.25, vout_max_v=12, vin_v=15))
    assert 'R2' not in p.values and p.actual['vout_min_v'] == pytest.approx(1.25) and p.actual['vout_max_v'] >= 12


def test_555_astable_close_and_ra_at_least_1k():
    p = pick(spec(circuit='555_astable', freq_hz=2))
    assert abs(p.error) < 0.03 and not p.warn and parse_value(p.values['R1'], 'ohm') >= 1000


def test_opamp_gain_11_uses_10k_100k():
    p = pick(spec(circuit='opamp_noninv', gain=11))
    assert (p.values['R1'], p.values['R2']) == ('10k', '100k') and p.actual['gain'] == 11


def test_far_result_warns():
    p = pick(spec(circuit='555_astable', freq_hz=0.1))
    assert p.warn == (abs(p.error) > 0.10)


def test_every_circuit_explains_its_formula():
    for s in (spec(circuit='555_monostable', time_s=10), spec(circuit='555_pwm'), spec(circuit='opamp_noninv', gain_min=1, gain_max=11)):
        p = pick(s)
        assert p.steps and all('=' in line for line in p.steps) and p.text
