import random

import pytest

from dataset.kicad_nets import board_nets
from dataset.labels import keyword_rule, label
from pcb_checker.llm_format import (facts, nets_answer, nets_messages, parse_roles, summary_is_safe,
                                    summary_messages)
from pcb_checker.rules import Issue


def pin(ref, func='', type='passive', value='x', number='1'):
    return dict(ref=ref, number=number, value=value, func=func, type=type)


def test_read_kicad_pcb():
    text = '''(kicad_pcb (net 1 "+5V") (footprint "a:b" (property "Reference" "U1") (property "Value" "L7805 (TO-220)")
      (pad "1" thru_hole rect (at 0 0) (net 1 "+5V") (pinfunction "VI") (pintype "power_in"))
      (pad "1" smd rect (net 1 "+5V") (pinfunction "VI") (pintype "power_in"))
      (pad "2" smd rect (net 2 "unconnected-(U1-NC)") (pintype "no_connect"))
      (pad "3" smd rect)))'''
    assert board_nets(text) == {'+5V': [pin('U1', 'VI', 'power_in', 'L7805 (TO-220)')]}


@pytest.mark.parametrize('name, pins, want', [
    ('Net-(U1-VI)', [pin('U1', 'VI', 'power_in'), pin('J1')], 'power'),
    ('GND', [pin('U1', 'GND', 'power_in'), pin('C1')], 'ground'),
    ('B-', [pin('U5', 'GND', 'power_in'), pin('Q1')], None),
    ('/SDA_3V3', [pin('U1', 'PA8', 'bidirectional'), pin('R1')], 'signal'),
    ('/10V_ENABLE', [pin('U1', 'GPIO2', 'bidirectional'), pin('U2', 'EN', 'input')], 'signal'),
    ('+10V', [pin('J1'), pin('C1')], 'power'),
    ('/Power/SW', [pin('U9', 'SW', 'input'), pin('L1')], 'power'),
    ('Net-(D1-K)', [pin('D1'), pin('R1')], None),
    ('Net-(U8-ISEN)', [pin('U8', 'ISEN', 'input'), pin('R1')], None),
    ('/MOTOR_A', [pin('U2', 'OUT1', 'output'), pin('J3')], None),
])
def test_label(name, pins, want):
    assert label(name, pins) == want


def test_keyword_rule_is_fooled_by_names():
    assert keyword_rule('+3V3') == keyword_rule('SDA_3V3') == 'power'
    assert keyword_rule('PGND') == 'ground'
    assert keyword_rule('N$12') == 'signal'


def test_nets_prompt_hides_pin_functions_and_round_trips():
    user = nets_messages([('N$1', [('C1', '1', '100nF'), ('U1', '3', 'L7812')])])[1]['content']
    assert user == '1. N$1: U1.3(L7812), C1.1(100nF)'
    roles = ['power', 'signal']
    assert parse_roles(nets_answer(roles), 2) == roles
    assert parse_roles('<think>{}</think>\n' + nets_answer(roles), 2) == roles
    for bad in ('', 'power', '{"1": "power"}', '{"1": "power", "2": "clock"}', '{"1": "power", "2":'):
        assert parse_roles(bad, 2) is None


def test_facts_are_merged_and_ranked():
    box = [(0, 0, 1, 1)]
    got = facts([Issue('edge_gap', None, 'top', .1, .2, box, ''), Issue('power_width', '+12V', 'top', .254, .781, box, ''),
                 Issue('edge_gap', None, 'top', .05, .2, box, '')])
    assert [(f['rule'], f['measured'], f['count']) for f in got] == [('power_width', .25, 1), ('edge_gap', .05, 2)]
    assert '+12V | ด้านบน | วัดได้ 0.25 mm | ต้อง 0.78 mm | 1 จุด' in summary_messages(got)[1]['content']


def test_summary_guard():
    f = facts([Issue('power_width', '+12V', 'top', .254, .781, [(0, 0, 1, 1)], '')])
    assert summary_is_safe('1. เส้น +12V ด้านบนกว้าง 0.25 mm ควรขยายเป็น 0.78 mm ขึ้นไป', f)
    assert not summary_is_safe('1. เส้น +12V ด้านบนกว้าง 0.25 mm ควรขยายเป็น 0.80 mm ขึ้นไป', f)
    assert not summary_is_safe('1. เส้น +5V ด้านบนกว้าง 0.25 mm ควรขยายเป็น 0.78 mm ขึ้นไป', f)
    assert not summary_is_safe('ไม่พบปัญหา', f)
    assert summary_is_safe('ไม่พบปัญหาในข้อที่ตรวจ', [])


def test_synthetic_boards_are_consistent():
    from dataset.synth import make_board
    seen = set()
    for seed in range(300):
        nets = make_board(random.Random(seed))
        names = [n for n, _, _ in nets]
        assert len(set(names)) == len(names)
        pins = [(r, n) for _, ps, _ in nets for r, n, _ in ps]
        assert len(set(pins)) == len(pins), 'ขาเดียวต่อสองเส้น'
        seen |= {role for *_, role in nets}
        by = dict((n, role) for n, _, role in nets)
        assert by.get('SDA_3V3', 'signal') == 'signal'
    assert seen == {'power', 'ground', 'signal'}


def test_generated_summaries_pass_the_guard():
    from dataset.summaries import make_summary
    for seed in range(500):
        found, text = make_summary(random.Random(seed))
        assert summary_is_safe(text, found), text


def test_internal_chip_nodes_are_not_rails():
    assert label('Net-(U1-VCP)', [pin('U1', 'VCP', 'power_in'), pin('C1'), pin('R1')]) is None
    assert label('Net-(U1-VDDPIX)', [pin('U1', 'VDDPIX', 'power_in'), pin('C1')]) is None
    assert label('+3V3', [pin('U1', 'VDD', 'power_in'), pin('C1')]) == 'power'


def _board(repo, prefix, n=12):
    nets = {f'/{prefix}{i}': [pin('U1', 'IO', 'bidirectional', number=str(i)), pin(f'R{i}')] for i in range(n)}
    return {'repo': repo, 'path': prefix, 'nets': nets | {'+5V': [pin('U1', 'VDD', 'power_in')] * 2}}


def test_copies_and_same_owner_share_a_group_and_old_revisions_are_dropped():
    from dataset.build import group_boards, labelled
    boards = [_board('ann/x', 'A'), _board('bob/fork', 'A'), _board('ann/y', 'B'), _board('cat/z', 'C')]
    groups = sorted(group_boards(boards), key=len)
    assert [len(g) for g in groups] == [1, 3]
    assert len(labelled(groups[1])) == 2


def test_dataset_files_have_no_leak_between_splits():
    import json

    from dataset.build import DATA
    if not (DATA / 'test.jsonl').exists():
        pytest.skip('ยังไม่ได้สร้างชุดข้อมูล')
    owners, users = {}, {}
    for k in ('train', 'val', 'test'):
        rows = [json.loads(s) for s in (DATA / f'{k}.jsonl').read_text(encoding='utf-8').splitlines()]
        owners[k] = {r['source'].split('/')[0] for r in rows} - {'synthetic'}
        users[k] = {r['messages'][1]['content'] for r in rows if r['task'] == 'nets'}
        for r in rows:
            if r['task'] == 'nets':
                assert parse_roles(r['messages'][2]['content'], len(r['roles'])) == r['roles']
        if k == 'test':
            assert all(r['source'] != 'synthetic' for r in rows if r['task'] == 'nets')
    for a, b in (('train', 'test'), ('train', 'val'), ('val', 'test')):
        assert not owners[a] & owners[b] and not users[a] & users[b]


# ---- งาน current ----
from pcb_checker.easyeda import Pin  # noqa: E402
from pcb_checker.llm_format import (MAX_PINS, current_answer, current_line, current_messages,  # noqa: E402
                                    parse_currents, visible_pins)
from pcb_checker.parts import Estimate, Table  # noqa: E402

T = Table.load()


def test_visible_pins_put_sources_first():
    pins = [Pin(f'R{i}', '1', '10k') for i in range(9)] + [Pin('J1', '1', 'DC-005')]
    shown = visible_pins(pins, T)
    assert shown[0].ref == 'J1' and len(shown) == MAX_PINS


def test_visible_pins_non_passive_before_passive():
    pins = [Pin('R1', '1', '10k'), Pin('U7', '3', 'TL072'), Pin('U2', '1', 'L298N'), Pin('U3', '3', 'LM7805')]
    assert [p.ref for p in visible_pins(pins, T)] == ['U3', 'U2', 'U7', 'R1']


def test_current_line_shows_pin_name():
    assert 'U2.3 VO(LM7805)' in current_line(1, 'VCC', [Pin('U2', '3', 'LM7805', 'VO')], T)
    assert current_line(2, None, [Pin('U2', '3', 'LM7805')], T) == '2. ไม่ทราบชื่อ: U2.3(LM7805)'


def test_current_messages_system_lists_levels():
    system = current_messages([('VCC', [Pin('U2', '3', 'LM7805')])], T)[0]['content']
    assert all(str(x) in system for x in ('0.1', '0.3', '0.5', '10')) and 'null' in system


def test_current_answer_roundtrip():
    text = current_answer([Estimate(2, ('U2',)), None])
    assert parse_currents(text, 2) == [{'amps': 2, 'by': ('U2',)}, None]


@pytest.mark.parametrize('text', ['{"1": {"amps": 1.5, "by": []}}', '{"1": {"amps": 2}}', 'ไม่รู้',
                                  '{"1": {"amps": 2, "by": ["U1"]}, "2": null}', '{"1": {"amps": 2, "by": []}}'])
def test_parse_currents_rejects(text):
    assert parse_currents(text, 1) is None


def test_parse_currents_strips_think():
    assert parse_currents('<think>x</think>{"1": {"amps": null}}', 1) == [None]


def test_old_task_format_unchanged():
    assert nets_messages([('VCC', [('U1', '1', 'X')])])[1]['content'] == '1. VCC: U1.1(X)'


def test_visible_pins_show_unknown_connector_before_passives():
    """ขั้วต่อที่ไม่อยู่ในตารางทำให้ไม่รู้โหลด จึงต้องให้โมเดลเห็นก่อน R/C"""
    pins = [Pin('R1', '1', '10k'), Pin('C1', '1', '1uF'), Pin('J2', '1', 'KF301-2P')]
    assert visible_pins(pins, T)[0].ref == 'J2'


def test_current_prompt_states_mixed_rule():
    from pcb_checker.llm_format import CURRENT_SYSTEM
    assert 'ผลรวม' in CURRENT_SYSTEM and 'ไม่รู้จัก' in CURRENT_SYSTEM


def test_mix_repeats_current_and_keeps_half_of_circuit():
    from dataset.build import mix
    old = [{'task': 'nets', 'i': i} for i in range(10)]
    current = [{'task': 'current', 'i': i} for i in range(4)]
    circuit = [{'task': 'circuit', 'i': i} for i in range(8)]
    rows = mix(old, current, circuit, random.Random(1), current_repeat=2, circuit_share=.5)
    tasks = [r['task'] for r in rows]
    assert tasks.count('nets') == 10 and tasks.count('current') == 8 and tasks.count('circuit') == 4
    assert len({r['i'] for r in rows if r['task'] == 'circuit'}) == 4   # คนละตัว ไม่ซ้ำ
    assert tasks != sorted(tasks, key=['nets', 'current', 'circuit'].index)  # สับแล้ว


def test_auto_rows_only_add_hidden_name_examples():
    from dataset.build import auto_rows
    nets = [('VCC', [('U1', '1', 'x')], 'power'), ('GND', [('U1', '2', 'x')], 'ground'),
            ('SDA', [('U1', '3', 'x')], 'signal')]
    rows = auto_rows([('a', nets), ('b', nets)], 3, random.Random(1))
    assert rows and {r['variant'] for r in rows} == {'auto'}
    assert sum(len(r['roles']) for r in rows) == 2 * 3 * 3
    assert not {'VCC', 'GND', 'SDA'} & {n for r in rows for n in r['names']}
