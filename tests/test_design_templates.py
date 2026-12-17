import pytest

from design_cases import CASES, made
from pcb_checker.design.symbols import load, pin_at
from pcb_checker.design.templates import dangling, drawn_nets


def test_symbols_from_user_files_are_complete():
    syms = load()
    assert {'Timer:NE555P', 'Regulator_Linear:LM317_TO-220', 'Amplifier_Operational:LM358', 'Device:R_US', 'Device:LED'} <= set(syms)
    assert set(syms['Timer:NE555P'].pins) == {str(i) for i in range(1, 9)}


@pytest.mark.parametrize('circuit,extra', CASES)
def test_drawing_matches_declared_nets(circuit, extra):
    t = made(circuit, extra)
    declared = sorted(sorted(set(v)) for v in t.nets.values())
    assert sorted(sorted(n) for n in drawn_nets(t)) == declared


@pytest.mark.parametrize('circuit,extra', CASES)
def test_every_wire_end_touches_a_pin_or_wire(circuit, extra):
    assert not dangling(made(circuit, extra))


@pytest.mark.parametrize('circuit,extra', CASES)
def test_every_valued_part_is_placed(circuit, extra):
    t = made(circuit, extra)
    assert all(p.footprint for p in t.parts if not p.ref.startswith('#'))
    assert len({(p.ref, p.unit) for p in t.parts}) == len(t.parts)


def test_pin_at_flips_library_y():
    s = load()['Device:R_US']
    assert pin_at(s, '1', (100, 100), 0)[1] < 100
