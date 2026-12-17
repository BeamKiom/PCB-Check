import json
import random
import re

from dataset.synth_design import HUMAN, SENTENCES, design_rows, human_rows
from pcb_checker.design.spec import CIRCUITS, check_spec
from pcb_checker.llm_format import design_answer, parse_design


def test_test_templates_never_used_in_training():
    rng = random.Random(1)
    train = {r['template'] for r in design_rows(rng, 2000, 'train')}
    test = {r['template'] for r in design_rows(rng, 500, 'test')}
    assert train and test and not train & test


def test_answers_match_want_and_pass_check_spec():
    for r in design_rows(random.Random(2), 300, 'train') + design_rows(random.Random(2), 300, 'test'):
        assert parse_design(r['messages'][2]['content']) == r['want']
        assert r['want']['circuit'] == 'unknown' or check_spec(r['want']).problem is None
        assert r['messages'][1]['content'] == r['text']


def test_unknown_share_is_about_15_percent():
    rows = design_rows(random.Random(3), 1000, 'train')
    assert 0.10 < sum(r['want']['circuit'] == 'unknown' for r in rows) / 1000 < 0.20


def test_enough_templates_and_every_circuit_appears():
    assert all(len(SENTENCES[c]) >= 10 for c in CIRCUITS) and len(SENTENCES['unknown']) >= 15
    got = {r['want']['circuit'] for r in design_rows(random.Random(4), 400, 'train')}
    assert got == set(CIRCUITS) | {'unknown'}


def test_numbers_in_text_are_the_ones_in_the_answer():
    """ตัวเลขที่สุ่มต้องโผล่ในประโยคจริง (กันแม่แบบที่ลืมใส่ช่อง แล้วเฉลยมีค่าที่ประโยคไม่ได้บอก)"""
    for r in design_rows(random.Random(5), 300, 'train'):
        if r['want']['circuit'] == 'unknown':
            continue
        assert re.search(r'\d', r['text']), r['text']


def test_human_set_has_40_checked_sentences_not_in_templates():
    rows = human_rows()
    assert len(rows) >= 40 and len({r['text'] for r in rows}) == len(rows)
    circuits = {r['want']['circuit'] for r in rows}
    assert circuits == set(CIRCUITS) | {'unknown'}
    for r in rows:
        assert r['source'] == 'human' and r['messages'][2]['content'] == design_answer(r['want'])
        assert r['want']['circuit'] == 'unknown' or check_spec(r['want']).problem is None, r['text']
    literal = {re.sub(r'\{\w+\}', '', t) for ts in SENTENCES.values() for t in ts}
    assert not {r['text'] for r in rows} & literal
    assert len(HUMAN) == len(rows)
