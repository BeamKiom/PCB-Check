import pytest

from pcb_checker.currents import Guess, ground_guess, reconcile
from pcb_checker.easyeda import Pin
from pcb_checker.interpret import guess_currents
from pcb_checker.parts import Table

T = Table.load()
OUT = [Pin('U2', '3', 'LM7805'), Pin('C2', '1', '100nF')]


@pytest.mark.parametrize('answer, want', [
    ('invalid', Guess(2, ('U2',), True, 'table')),
    ({'amps': 2, 'by': ('Q7',)}, Guess(2, ('U2',), True, 'table')),       # by ไม่อยู่บนเส้น
    ({'amps': 5, 'by': ('U2',)}, Guess(2, ('U2',), False, 'table')),      # เดาเกินตาราง
    ({'amps': 0.5, 'by': ('U2',)}, Guess(2, ('U2',), False, 'table')),    # ต่ำกว่าเกิน 1 ขั้น
    ({'amps': 1, 'by': ('U2',)}, Guess(1, ('U2',), True, 'model')),       # ต่ำกว่า 1 ขั้น ยอมรับ
    (None, Guess(2, ('U2',), True, 'table')),
    ({'amps': 0.7, 'by': ('U2',)}, Guess(2, ('U2',), True, 'table')),     # ไม่อยู่ในขั้น
])
def test_reconcile(answer, want):
    assert reconcile(answer, OUT, T) == want


def test_unknown_everywhere_gives_no_guess():
    assert reconcile(None, [Pin('U1', '1', 'TL072')], T) == Guess(None, (), False, None)


def test_model_used_for_unknown_part():
    assert reconcile({'amps': 1, 'by': ('U1',)}, [Pin('U1', '1', 'XYZ123')], T) == Guess(1, ('U1',), True, 'model')


def test_reconcile_uses_board_estimate_when_given():
    from pcb_checker.parts import Estimate
    assert reconcile({'amps': 1, 'by': ('U2',)}, OUT, T, Estimate(0.5, ('U9',))) == Guess(0.5, ('U9',), False, 'table')


def test_guess_currents_falls_back_without_model(monkeypatch):
    monkeypatch.delenv('PCB_MODEL_URL', raising=False)
    assert guess_currents([('VCC', OUT)], T)['VCC'].source == 'table'


def test_guess_currents_follows_regulator_to_its_load(monkeypatch):
    monkeypatch.delenv('PCB_MODEL_URL', raising=False)
    nets = [('VIN', [Pin('U2', '1', 'LM7805'), Pin('J1', '1', 'DC-005')]),
            ('5V', [Pin('U2', '3', 'LM7805'), Pin('U5', '1', 'WS2812B')])]
    got = guess_currents(nets, T)
    assert got['VIN'].amps == got['5V'].amps == 0.1


def test_guess_currents_uses_model_answers(monkeypatch):
    import pcb_checker.interpret as interpret
    monkeypatch.setattr(interpret, 'ask', lambda messages: '{"1": {"amps": 1, "by": ["U1"]}, "2": {"amps": null}}')
    got = guess_currents([('A', [Pin('U1', '1', 'XYZ123')]), ('B', [Pin('R1', '1', '10k')])], T)
    assert got['A'] == Guess(1, ('U1',), True, 'model') and got['B'] == Guess(None, (), False, None)


def test_ground_guess_takes_largest_rail():
    g = {'5V': Guess(2, ('U2',), True, 'table'), '3V3': Guess(0.5, ('U3',), False, 'model'), 'X': Guess(None, (), False, None)}
    assert ground_guess(g) == Guess(2, (), False, 'model')
    assert ground_guess({}) == Guess(None, (), False, None)
