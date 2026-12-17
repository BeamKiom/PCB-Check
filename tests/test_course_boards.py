"""ปัญหาที่เจอจากบอร์ดวิชาเรียนของผู้ใช้ (KiCad, 17 ธ.ค.)"""
import json

import pytest

from pcb_checker import interpret
from pcb_checker.board import Board
from pcb_checker.circuits import CircuitTable
from pcb_checker.easyeda import DesignReadError, Design, _offset
from pcb_checker.keywords import keyword_rule
from pcb_checker.kicad import part_value
from pcb_checker.parts import Table


def test_unconnected_nets_are_not_sent_to_model(monkeypatch):
    sent = []

    def fake(messages, timeout=60):
        sent.append(messages[-1]['content'])
        return json.dumps({'1': 'ground', '2': 'power'})
    monkeypatch.setattr(interpret, 'ask', fake)
    nets = [('GNDREF', [('U1', '1', 'X')]), ('unconnected-(RV1-Pad1)', [('RV1', '1', '5K')]),
            ('Net-(J2-Pin_1)', [('J2', '1', 'output')])]
    roles, by_model = interpret.net_roles(nets)
    assert roles == ['ground', 'signal', 'power'] and by_model == 2
    assert 'unconnected' not in sent[0]


def test_one_odd_answer_falls_back_only_for_that_net(monkeypatch):
    monkeypatch.setattr(interpret, 'ask', lambda m, timeout=60: json.dumps({'1': 'power', '2': 'maybe'}))
    roles, by_model = interpret.net_roles([('Net-(D1-+)', []), ('VCC_5V', [])])
    assert roles == ['power', keyword_rule('VCC_5V')] and by_model == 1


def test_kicad_value_with_package_suffix_matches():
    assert CircuitTable.load().match('LM317_TO-220')['family'] == 'LM317'
    assert Table.load().match(part_value('LM7805_TO-220')) is not None
    assert part_value('SANYOU_SRD_Form_C') == 'SANYOU_SRD_Form_C' and part_value('R_US') == 'R_US'


def test_design_without_pads_says_so():
    with pytest.raises(DesignReadError, match='ไม่มีอุปกรณ์') as e:
        _offset(Board([], []), Design())
    assert '.json' not in str(e.value)
