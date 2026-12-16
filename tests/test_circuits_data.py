import json
import random

import pytest

from dataset.build import SEED, load_boards
from dataset.circuits import Labels, circuit_rows
from dataset.synth_circuits import make_circuit_board
from pcb_checker.llm_format import CIRCUIT_BATCH, KINDS, parse_circuits

LABELS = Labels.load()


@pytest.fixture(scope='module')
def rows():
    return circuit_rows(load_boards(), random.Random(SEED + 3), LABELS)


@pytest.mark.parametrize('value, kind', [
    ('TLV7031DPWR', 'opamp'), ('TLV74318PDBVR', 'power_linear'), ('INA260', 'sensor'), ('INA181-A1', 'opamp'),
    ('NE555P', 'timer'), ('L7805', 'power_linear'), ('ESP32-S3-WROOM-1-N16R8', 'mcu'), ('74HC595', 'other'),
    ('LM2596S-ADJ', 'power_buck'), ('CH340E', 'comm'), ('TP4057-42-SOT26-R', 'charger'), ('GBU4D', 'rectifier'),
    # แก้ตามที่ตรวจ data/test_circuit_review.csv 16 ธ.ค. 2569
    ('MaxLinear_XR22417-48', 'comm'), ('Dialog_SLG5NT1487V', 'other'), ('ICE40HX4K-TQ144', 'other'),
    ('B0505S-1WR2', 'other'), ('DD4012SB_5V', 'power_buck'),
])
def test_labels_match(value, kind):
    assert LABELS.match(value)['kind'] == kind


def test_unknown_is_none():
    assert LABELS.match('ZZQ9981') is None
    assert LABELS.match('~') is None


def test_every_kind_has_a_label():
    assert {e['kind'] for e in LABELS.entries} == set(KINDS)


def test_names_match_their_own_entry():
    for e in LABELS.entries:
        for n in e['names'] + e['test_only']:
            assert LABELS.match(n) is e, n


def test_synthetic_board_shape():
    nets = make_circuit_board(random.Random(1))
    assert nets and all(isinstance(n, str) and pins and role in ('power', 'ground', 'signal') for n, pins, role in nets)


def _items(split):
    for r in split:
        yield from zip(r['refs'], r['values'], r['want'], r['seen'])


def test_no_test_only_name_in_train(rows):
    hidden = LABELS.hidden
    for split in ('train', 'val'):
        for _, value, _, _ in _items(rows[split]):
            assert not LABELS.is_hidden(value), value
    assert hidden and any(not seen for *_, seen in _items(rows['test']))


def test_null_share_in_range(rows):
    items = [w for s in rows.values() for *_, w, _ in _items(s)]
    share = sum(w is None for w in items) / len(items)
    assert .15 <= share <= .25, share


def test_rows_total_in_range(rows):
    assert 800 <= sum(len(s) for s in rows.values()) <= 1200


def test_rows_answer_round_trips(rows):
    for r in rows['test'][:50]:
        got = parse_circuits(r['messages'][2]['content'], len(r['refs']))
        assert [g[0] if g else None for g in got] == r['want']


def test_row_fields(rows):
    r = rows['train'][0]
    assert r['task'] == 'circuit' and r['messages'][0]['role'] == 'system' and len(r['messages']) == 3
    assert len(r['refs']) == len(r['want']) == len(r['seen']) <= CIRCUIT_BATCH == 5
    json.dumps(r, ensure_ascii=False)


def test_old_tests_unchanged():
    """งานใหม่ต้องไม่ทำให้ข้อสอบของงานเดิมเปลี่ยน ผลก่อน/หลังเทรนของเดิมจึงเทียบกันได้"""
    from dataset.build import DATA, build
    from dataset.currents import current_rows
    from pcb_checker.parts import Table
    boards = load_boards()
    text = ''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in build(boards)['test'])
    assert text == (DATA / 'test.jsonl').read_text(encoding='utf-8')
    current = current_rows(boards, random.Random(SEED + 1), Table.load())['test']
    assert ''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in current) == (DATA / 'test_current.jsonl').read_text(encoding='utf-8')


def test_long_questions_are_split(rows):
    from dataset.circuits import MAX_CHARS
    for split in rows.values():
        for r in split:
            assert len(r['messages'][1]['content']) <= MAX_CHARS or len(r['refs']) == 1
