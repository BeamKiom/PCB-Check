import pytest

from design_cases import CASES, spec_of
from pcb_checker.design import verify
from pcb_checker.design.templates import template
from pcb_checker.design.values import pick


@pytest.mark.parametrize('circuit,extra', CASES)
def test_checker_agrees_with_designer(circuit, extra):
    s = spec_of(circuit, extra)
    p = pick(s)
    v = verify(template(circuit, p, s), p, s)
    assert v.ok, (v.text, v.advice)


def test_wrong_value_is_caught():
    s = spec_of('555_astable', {'freq_hz': 2})
    p = pick(s)
    p.values['C1'] = '10µF'
    assert not verify(template('555_astable', p, s), p, s).ok
