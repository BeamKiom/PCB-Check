from tools.distinct_design import distinct_exact


def row(text):
    return {'text': text, 'want': {'circuit': 'led', 'vin_v': 5}}


GOOD, BAD = '{"circuit": "led", "vin_v": 5}', '{"circuit": "led", "vin_v": 9}'


def test_repeated_sentence_counts_once():
    rows = [row('ไฟ LED 5V'), row('ไฟ LED 5 V'), row('ไฟled5v'), row('หลอด 5V')]
    assert distinct_exact(rows, [BAD, BAD, BAD, GOOD]) == (2, .5)


def test_mixed_answers_to_one_sentence_are_averaged():
    rows = [row('ไฟ LED 5V'), row('ไฟ LED 5 V')]
    assert distinct_exact(rows, [GOOD, BAD]) == (1, .5)
