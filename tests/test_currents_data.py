import json
import random

import pytest

from dataset.build import DATA, SEED, build, load_boards
from dataset.currents import current_rows
from pcb_checker.llm_format import MAX_PINS, parse_currents
from pcb_checker.parts import Table

T = Table.load()


@pytest.fixture(scope='module')
def built():
    boards = load_boards()
    old = ''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in build(boards)['test'])
    return {'old_test_text': old, 'current': current_rows(boards, random.Random(SEED + 1), T)}


def test_old_test_file_unchanged(built):
    assert (DATA / 'test.jsonl').read_text(encoding='utf-8') == built['old_test_text']


def test_null_share(built):
    for rows in built['current'].values():
        nets = [w for r in rows for w in r['want']]
        assert .15 <= sum(w is None for w in nets) / len(nets) <= .25


def test_test_only_names_stay_out_of_train(built):
    hidden = Table.load(hide_test_only=True)
    for r in built['current']['train'] + built['current']['val']:
        for pins in r['pins']:
            for _, _, value, _ in pins:
                assert not (T.match(value) and hidden.match(value) is None), value


def test_test_has_seen_and_unseen(built):
    flags = [u for r in built['current']['test'] for u in r['unseen']]
    assert 0 < sum(flags) < len(flags)


def test_label_uses_visible_pins_only(built):
    for r in built['current']['train'][:200]:
        for pins, want in zip(r['pins'], r['want']):
            assert len(pins) <= MAX_PINS
            assert want is None or set(want['by']) <= {p[0] for p in pins}


def test_answer_matches_want(built):
    for r in built['current']['val']:
        got = parse_currents(r['messages'][-1]['content'], len(r['want']))
        assert got == [None if w is None else {'amps': w['amps'], 'by': tuple(w['by'])} for w in r['want']]


def test_real_boards_do_not_cross_splits(built):
    real = {k: {r['source'] for r in rows} - {'synthetic'} for k, rows in built['current'].items()}
    assert real['test'] and not (real['test'] & real['train']) and not (real['val'] & real['train'])


def test_some_rows_keep_pin_names(built):
    funcs = [any(p[3] for pins in r['pins'] for p in pins) for r in built['current']['train'] if r['source'] != 'synthetic']
    assert 0 < sum(funcs) < len(funcs)


def test_label_falls_back_when_hidden_pins_are_unknown():
    from dataset.currents import label
    from pcb_checker.easyeda import Pin
    from pcb_checker.parts import Table
    t = Table.load()
    pins = [Pin('USB1', 'A4', 'USB-C 16P'), Pin('U1', '2', 'ESP32-WROOM-32')] + \
           [Pin(f'U{i}', '1', 'TL072') for i in range(10, 20)]
    assert label(pins, t).amps == 3
    assert label(pins[:2], t).amps == 0.5
