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
