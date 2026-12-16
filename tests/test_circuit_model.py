import json

from pcb_checker import interpret
from pcb_checker.circuits import CircuitTable
from pcb_checker.easyeda import Pin
from pcb_checker.llm_format import (KINDS, circuit_answer, circuit_line, circuit_messages, ic_items,
                                    parse_circuits)

TABLE = CircuitTable.load()


def test_kinds():
    assert len(KINDS) == 13 and 'timer' in KINDS and 'other' in KINDS


def test_parse_circuits_valid_and_null():
    text = '{"1": {"kind": "timer", "name": "วงจรกำเนิดความถี่"}, "2": {"kind": null}}'
    assert parse_circuits(text, 2) == [('timer', 'วงจรกำเนิดความถี่'), None]


def test_parse_circuits_rejects_unknown_kind():
    assert parse_circuits('{"1": {"kind": "rocket", "name": "x"}}', 1) is None


def test_parse_circuits_wrong_count():
    assert parse_circuits('{"1": {"kind": null}}', 2) is None
    assert parse_circuits('not json', 1) is None


def test_answer_round_trips():
    labels = [('motor', 'วงจรขับมอเตอร์'), None, ('mcu', 'ไมโครคอนโทรลเลอร์')]
    assert parse_circuits(circuit_answer(labels), 3) == labels


def _nets(n_pins):
    nets = {'GND': [Pin('U4', '1', 'XYZ123')]}
    for i in range(2, n_pins + 1):
        nets[f'N{i}'] = [Pin('U4', str(i), 'XYZ123'), Pin(f'R{i}', '1', '10k')]
    return nets


def test_circuit_line_limits():
    nets = _nets(20)
    items = ic_items(nets, {'GND': 'ground'})
    ref, value, pins = items[0]
    line = circuit_line(1, ref, value, pins)
    assert line.startswith('1. U4 (XYZ123): ')
    assert 'และอีก 12 ขา' in line
    assert '1→GND' in line


def test_ic_items_only_ics():
    nets = {'A': [Pin('U1', '1', 'X'), Pin('R1', '1', '1k'), Pin('IC2', '3', 'Y')]}
    assert [i[0] for i in ic_items(nets, {})] == ['IC2', 'U1']


def test_messages_have_system_prompt():
    msgs = circuit_messages(ic_items(_nets(3), {'GND': 'ground'}))
    assert msgs[0]['role'] == 'system' and 'timer' in msgs[0]['content']
    assert msgs[1]['content'].startswith('1. U4')


def test_guess_circuits_skips_known(monkeypatch):
    asked = []

    def fake(messages, timeout=60):
        asked.append(messages[1]['content'])
        return json.dumps({'1': {'kind': 'motor', 'name': 'วงจรขับมอเตอร์'}})
    monkeypatch.setattr(interpret, 'ask', fake)
    nets = {'VIN': [Pin('U1', '1', 'LM7805'), Pin('U2', '3', 'ABC999')], 'GND': [Pin('U1', '2', 'LM7805')]}
    found = interpret.guess_circuits(ic_items(nets, {'GND': 'ground'}), TABLE)
    assert len(asked) == 1 and 'U1 (LM7805)' not in asked[0]
    assert [(f.ref, f.kind, f.by, f.calc) for f in found] == [('U2', 'motor', 'model', None)]


def test_guess_circuits_model_down(monkeypatch):
    monkeypatch.setattr(interpret, 'ask', lambda messages, timeout=60: None)
    nets = {'VIN': [Pin('U2', '3', 'ABC999')]}
    assert interpret.guess_circuits(ic_items(nets, {}), TABLE) == []


def test_guess_circuits_drops_other_and_null(monkeypatch):
    monkeypatch.setattr(interpret, 'ask', lambda m, timeout=60: '{"1": {"kind": "other", "name": "x"}, "2": {"kind": null}}')
    nets = {'VIN': [Pin('U2', '3', 'ABC999'), Pin('U3', '1', 'DEF1')]}
    assert interpret.guess_circuits(ic_items(nets, {}), TABLE) == []
