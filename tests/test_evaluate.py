import pytest

from train.evaluate import keyword_answers, score

ROWS = [{'task': 'nets', 'variant': 'named', 'names': ['+5V', 'SDA_3V3'], 'roles': ['power', 'signal']},
        {'task': 'nets', 'variant': 'auto', 'names': [None, 'N$1'], 'roles': ['power', 'ground']},
        {'task': 'summary', 'variant': 'synthetic', 'facts': []}]


def test_perfect_answers():
    r = score(ROWS, ['{"1": "power", "2": "signal"}', '{"1": "power", "2": "ground"}', 'ไม่พบปัญหา'])
    assert r['named']['accuracy'] == r['auto']['accuracy'] == r['summary_safe'] == 1


def test_bad_json_counts_every_net_as_wrong():
    r = score(ROWS, ['power, signal', '{"1": "power"}', 'พบ 3 จุด'])
    assert r['named']['accuracy'] == r['named']['valid_json'] == r['summary_safe'] == 0
    assert r['auto']['confusion']['power']['invalid'] == 1


def test_keyword_baseline():
    r = score(ROWS, keyword_answers(ROWS))
    assert r['named']['accuracy'] == .5 and r['named']['per_role']['power']['precision'] == .5
    assert r['auto']['per_role']['power']['recall'] == 0
    assert r['auto']['macro_f1'] == pytest.approx(0)


# ---- งานที่ 3: เดากระแส ----
from pcb_checker.easyeda import Pin  # noqa: E402
from pcb_checker.llm_format import current_messages, parse_currents  # noqa: E402
from pcb_checker.parts import Table  # noqa: E402
from train.compare import current_table  # noqa: E402
from train.evaluate import current_scores, table_answers  # noqa: E402

T = Table.load()


def test_current_scores_counts_under_and_within_one():
    rows = [{'want': [{'amps': 2, 'by': ('U2',)}, {'amps': 1, 'by': ('J1',)}, None], 'unseen': [False, True, False],
             'pins': [[['U2', '3', 'LM7805', '']], [['J1', '1', 'X', '']], [['R1', '1', '10k', '']]]}]
    got = current_scores(rows, [[{'amps': 1, 'by': ('U2',)}, {'amps': 1, 'by': ('Q9',)}, None]])
    assert got['exact'] == 2 / 3 and got['within_one'] == 1 and got['under'] == .5
    assert got['by_on_net'] == .5 and got['unseen']['nets'] == 1


def test_current_scores_bad_json_and_nulls():
    rows = [{'want': [None, {'amps': 3, 'by': ['J1']}], 'unseen': [False, False],
             'pins': [[['R1', '1', '10k', '']], [['J1', '1', 'USB-C', '']]]},
            {'want': [None], 'unseen': [False], 'pins': [[['R2', '1', '1k', '']]]}]
    got = current_scores(rows, [[None, None], None])
    assert got['nets'] == 3 and got['valid_json'] == .5 and got['exact'] == 1 / 3
    assert got['null_precision'] == .5 and got['null_recall'] == .5
    assert got['seen']['nets'] == 3 and got['unseen']['nets'] == 0


def test_table_baseline_hides_test_only():
    row = {'messages': current_messages([('VCC', [Pin('U2', '3', 'MC7805')])], T), 'pins': [[['U2', '3', 'MC7805', '']]]}
    assert parse_currents(table_answers([row])[0], 1) == [None]


def test_table_baseline_answers_known_parts():
    row = {'messages': [], 'pins': [[['U2', '3', 'LM7805', '']]]}
    assert parse_currents(table_answers([row])[0], 1)[0]['by'] == ('U2',)


def test_current_table_lists_each_method():
    r = current_scores([{'want': [{'amps': 1, 'by': ['U1']}], 'unseen': [True], 'pins': [[['U1', '1', 'x', '']]]}],
                       [[{'amps': 1, 'by': ('U1',)}]])
    text = current_table({'table-current': r})
    assert '| table-current | 100.0% |' in text and 'ห่าง ≤1 ขั้น' in text


def _crow(want, seen, values=None):
    return {'task': 'circuit', 'want': want, 'seen': seen, 'refs': [f'U{i}' for i in range(len(want))],
            'values': values or ['X'] * len(want)}


def test_circuit_scores_counts():
    from train.evaluate import circuit_scores
    rows = [_crow(['timer', None, 'mcu'], [True, True, False]), _crow(['opamp'], [False])]
    answers = [[('timer', 'a'), ('mcu', 'b'), None], None]
    r = circuit_scores(rows, answers)
    assert r['items'] == 4 and r['valid_json'] == .5
    assert r['accuracy'] == .25
    assert r['null_precision'] == 0 and r['null_recall'] == 0
    assert r['seen'] == {'items': 2, 'accuracy': .5} and r['unseen'] == {'items': 2, 'accuracy': 0}


def test_circuit_table_baseline_hides_test_only():
    from pcb_checker.llm_format import parse_circuits
    from train.evaluate import table_answers
    rows = [_crow(['timer', 'timer', 'opamp'], [True, False, True], ['NE555', 'TLC555', 'TL072'])]
    got = parse_circuits(table_answers(rows)[0], 3)
    assert got[0][0] == 'timer' and got[1] is None and got[2] is None


def test_circuit_table_lists_each_method():
    from train.compare import circuit_table
    r = {'items': 4, 'valid_json': 1, 'accuracy': .5, 'null_precision': 1, 'null_recall': .5,
         'seen': {'items': 2, 'accuracy': 1}, 'unseen': {'items': 2, 'accuracy': 0}}
    text = circuit_table({'a': r, 'b': r})
    assert '| a |' in text and '| b |' in text and '50.0%' in text


@pytest.mark.parametrize('mode, task, ok', [
    ('model', 'nets', True), ('model', 'current', True), ('model', 'circuit', True),
    ('keyword', 'nets', True), ('keyword', 'current', False), ('keyword', 'circuit', False),
    ('table', 'nets', False), ('table', 'current', True), ('table', 'circuit', True),
])
def test_data_matches_mode(mode, task, ok):
    from train.evaluate import wrong_data
    assert (wrong_data(mode, task) is None) == ok
