import pytest

from pcb_checker.values import nearest_e24, parse_value, volts_from_name


@pytest.mark.parametrize('text, want', [
    ('10k', 10000), ('4k7', 4700), ('10K 1%', 10000), ('1M', 1e6), ('220', 220), ('0R', 0), ('2R2', 2.2),
    ('1.5k', 1500), ('100Ω', 100), ('10kΩ', 10000),
])
def test_ohms(text, want):
    assert parse_value(text, 'ohm') == pytest.approx(want)


@pytest.mark.parametrize('text', ['DNP', '', 'abc', None])
def test_ohms_unreadable(text):
    assert parse_value(text, 'ohm') is None


@pytest.mark.parametrize('text, want', [
    ('100nF', 1e-7), ('0.1uF', 1e-7), ('104', 1e-7), ('1n', 1e-9), ('4.7uF/25V', 4.7e-6), ('10u', 1e-5),
    ('22pF', 22e-12), ('4u7', 4.7e-6), ('100µF', 1e-4),
])
def test_farads(text, want):
    assert parse_value(text, 'farad') == pytest.approx(want)


@pytest.mark.parametrize('text', ['abc', '', 'DNP'])
def test_farads_unreadable(text):
    assert parse_value(text, 'farad') is None


@pytest.mark.parametrize('name, want', [
    ('+5V', 5), ('5V0', 5), ('3V3', 3.3), ('VCC_3.3V', 3.3), ('12V', 12), ('+12V-IN', 12), ('/+3V3', 3.3), ('-12V', -12),
])
def test_volts_from_name(name, want):
    assert volts_from_name(name) == pytest.approx(want)


@pytest.mark.parametrize('name', ['VCC', 'VBUS', 'GND', 'V5_SENSE', 'LED5', 'Net-(U1-Pad5)', 'VDD', ''])
def test_volts_unknown(name):
    assert volts_from_name(name) is None


def test_nearest_e24():
    assert nearest_e24(7700) == 7500
    assert nearest_e24(1000) == 1000
    assert nearest_e24(3.2e5) == 3.3e5
