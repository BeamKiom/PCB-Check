import pytest

from train.compare import table
from train.evaluate import keyword_answers, score
from train.train import IGNORE, encode, pad


class Tok:
    eos_token_id = 0

    def apply_chat_template(self, messages, add_generation_prompt, **_):
        assert add_generation_prompt and len(messages) == 2
        return 'ถาม:' + messages[1]['content']

    def __call__(self, text, add_special_tokens):
        return {'input_ids': [ord(c) for c in text]}


MESSAGES = [{'content': 's'}, {'content': 'ab'}, {'content': 'xy'}]


def test_only_the_answer_is_learned():
    r = encode(Tok(), MESSAGES, 99)
    assert len(r['input_ids']) == len(r['labels'])
    assert [x for x in r['labels'] if x != IGNORE] == [ord('x'), ord('y'), 0]
    assert r['labels'][:6] == [IGNORE] * 6


def test_too_long_is_an_error_not_a_silent_cut():
    with pytest.raises(ValueError):
        encode(Tok(), MESSAGES, 5)


def test_padding_is_masked():
    got = pad([{'input_ids': [1, 2, 3], 'labels': [IGNORE, 2, 3]}, {'input_ids': [4], 'labels': [4]}], 9)
    assert got == {'input_ids': [[1, 2, 3], [4, 9, 9]], 'labels': [[IGNORE, 2, 3], [4, IGNORE, IGNORE]],
                   'attention_mask': [[1, 1, 1], [1, 0, 0]]}


def test_compare_table():
    rows = [{'task': 'nets', 'variant': v, 'names': ['+5V'], 'roles': ['power']} for v in ('named', 'auto')]
    assert '| keyword | 100.0% |' in table({'keyword': score(rows, keyword_answers(rows))})
