import pytest

from pcb_checker.reader import read_board
from pcb_checker.rules import Limits, check_board, required_width

L = Limits.load()


def rules(report):
    return [i.rule for i in report.issues]


def run(folder, **currents):
    return check_board(read_board(folder), {k.replace('P', '+'): v for k, v in currents.items()}, L)


def test_ipc_2221_values():
    assert required_width(2, L) == pytest.approx(0.781, abs=.002)
    assert required_width(0.8855, L) == pytest.approx(0.254, abs=.001)


def test_thin_power_trace(make_board):
    d = make_board(top=[('line', 5, 5, 15, 5, 0.254, '+12V')])
    r = run(d, P12V=2)
    (i,) = r.issues
    assert (i.rule, i.net) == ('power_width', '+12V')
    assert i.measured == pytest.approx(.254, abs=.01) and i.required == pytest.approx(.781, abs=.01)
    assert run(d, P12V=.5).issues == []


def test_thin_line_inside_wide_copper_is_fine(make_board):
    top = [('rect', 4, 4, 12, 3, '+12V', 'D'), ('line', 5, 5, 15, 5, .254, '+12V')]
    assert run(make_board(top=top), P12V=2).issues == []


def test_short_neck_at_pad_is_fine(make_board):
    top = [('line', 5, 5, 10, 5, 1, '+12V'), ('line', 10, 5, 11.2, 5, .254, '+12V'), ('pad', 11.2, 5, .9, '+12V')]
    assert run(make_board(top=top), P12V=2).issues == []


def test_power_not_checked_is_reported(make_board):
    d = make_board(top=[('line', 5, 5, 15, 5, 0.254, '+12V')])
    assert any('กระแส' in s for s in run(d).skipped)
    assert any('+5V' in s for s in run(d, P5V=1).skipped)


def test_copper_gap(make_board):
    def b(gap):
        return make_board(top=[('line', 5, 5, 15, 5, .3, 'A'), ('line', 5, 5.3 + gap, 15, 5.3 + gap, .3, 'B')])
    r = run(b(.06))
    assert rules(r) == ['copper_gap'] and r.issues[0].measured == pytest.approx(.06, abs=.005)
    assert run(b(.15)).issues == []


def test_same_net_gap_is_ignored(make_board):
    assert run(make_board(top=[('line', 5, 5, 15, 5, .3, 'A'), ('line', 5, 5.35, 15, 5.35, .3, 'A')])).issues == []


def test_hole_gap(make_board):
    def b(gap):
        y = 8 + .5 + gap + .15
        return make_board(top=[('line', 5, y, 15, y, .3, 'A')], npth=[(10, 8, 1)])
    r = run(b(.1))
    assert rules(r) == ['hole_gap'] and r.issues[0].measured == pytest.approx(.1, abs=.005)
    assert run(b(.25)).issues == []


def test_trace_through_npth_is_an_error(make_board):
    r = run(make_board(top=[('line', 5, 8, 15, 8, .3, 'A')], npth=[(10, 8, 1)]))
    assert rules(r) == ['hole_gap'] and r.issues[0].measured == 0


def test_own_pad_is_not_a_hole_gap(make_board):
    pad = [('pad', 10, 10, 2, 'A'), ('line', 10, 10, 15, 10, .3, 'A')]
    assert run(make_board(top=pad, bottom=pad[:1], pth=[(10, 10, 1)])).issues == []


def test_edge_gap(make_board):
    assert rules(run(make_board(top=[('line', 5, .2, 15, .2, .2, 'A')]))) == ['edge_gap']
    assert run(make_board(top=[('line', 5, 1, 15, 1, .2, 'A')])).issues == []


def test_no_outline_is_skipped_not_passed(make_board):
    r = run(make_board(top=[('line', 5, .2, 15, .2, .2, 'A')], outline=None))
    assert r.issues == [] and any('ขอบบอร์ด' in s for s in r.skipped)


def test_annular_ring(make_board):
    def b(d):
        return make_board(top=[('pad', 10, 10, d, 'A')], bottom=[('pad', 10, 10, 2, 'A')], pth=[(10, 10, 1)])
    r = run(b(1.2))
    assert rules(r) == ['ring'] and r.issues[0].measured == pytest.approx(.1, abs=.01)
    assert run(b(1.5)).issues == []


def test_message_is_short_thai_with_numbers(make_board):
    t = run(make_board(top=[('line', 5, 5, 15, 5, 0.254, '+12V')]), P12V=2).issues[0].text
    assert '+12V' in t and '0.25' in t and '0.78' in t and len(t) < 120


def test_rounding_noise_is_not_reported(make_board):
    d = make_board(top=[('pad', 10, 10, 1.354, 'A')], bottom=[('pad', 10, 10, 2, 'A')], pth=[(10, 10, 1)])
    assert run(d).issues == []  # วงทองแดง 0.177 เทียบกับเกณฑ์ 0.18


def test_same_ring_problem_is_one_issue_with_many_boxes(make_board):
    pads = [('pad', x, 10, 1.2, None) for x in (4, 8, 12)]
    (i,) = run(make_board(top=pads, bottom=pads, pth=[(x, 10, 1) for x in (4, 8, 12)])).issues
    assert len(i.boxes) == 3 and '3 จุด' in i.text


def test_thin_diagonal_trace(make_board):
    assert rules(run(make_board(top=[('line', 5.123, 5.456, 14.789, 11.357, 0.254, '+12V')]), P12V=2)) == ['power_width']


WIDE = [('line', 5, 5, 15, 5, 1, '+12V')]
SQUARE = [(0, 0, 20, 0), (20, 0, 20, 20), (20, 20, 0, 20), (0, 20, 0, 0)]


def test_closed_outline_is_fine(make_board):
    assert run(make_board(top=WIDE)).outline_open is None
    # เส้นเกิน (เช่น แนวตัด) และช่องเจาะข้างในไม่ใช่ขอบแหว่ง
    extra = [(0, 10, 25, 10), (8, 8, 9, 8), (9, 8, 9, 9), (9, 9, 8, 8)]
    assert run(make_board(top=WIDE, outline=SQUARE + extra)).outline_open is None
    # ปลายไม่ตรงกันระดับการปัดเศษ
    assert run(make_board(top=WIDE, outline=SQUARE[:3] + [(0, 20, 0, .005)])).outline_open is None


def test_open_outline_is_reported(make_board):
    r = run(make_board(top=WIDE, outline=SQUARE[:3] + [(0, 20, 0, .2)]))
    assert '0.20 mm' in r.outline_open.text and len(r.outline_open.boxes) == 1
    x1, y1, x2, y2 = r.outline_open.boxes[0]
    assert x1 < 0 < x2 and y1 < 0 and y2 > .2
    assert not any('ขอบ' in s for s in r.passed)
    # ขาดไปทั้งด้าน และช่องข้างในที่ปิดสนิทต้องไม่ทำให้ดูเหมือนปิด
    inner = [(8, 8, 9, 8), (9, 8, 9, 9), (9, 9, 8, 8)]
    r = run(make_board(top=WIDE, outline=SQUARE[:3] + inner))
    assert '20.00 mm' in r.outline_open.text and len(r.outline_open.boxes) == 2


def test_passed_checks_are_listed_with_numbers(make_board):
    r = run(make_board(top=WIDE, pth=[(5, 5, .4)]), P12V=2)
    assert r.issues == [] and any('+12V' in s and '1.00 mm' in s and '0.78 mm' in s for s in r.passed)
    assert len(r.passed) == 6  # ความกว้าง, รู, ระยะห่าง, ขอบ, วงรอบรู, ขอบปิด


def test_failed_or_skipped_checks_are_not_listed_as_passed(make_board):
    r = run(make_board(top=[('line', 5, 5, 15, 5, .254, '+12V'), ('line', 5, 5.3, 15, 5.3, .254, 'B')], outline=None), P12V=2, P5V=1)
    assert sorted(rules(r)) == ['copper_gap', 'power_width'] and r.passed == []


def test_thin_line_inside_wide_copper_passes_without_a_false_width(make_board):
    top = [('rect', 4, 4, 12, 3, '+12V', 'D'), ('line', 5, 5, 15, 5, .254, '+12V')]
    (text,) = [s for s in run(make_board(top=top), P12V=2).passed if '+12V' in s]
    assert '0.25' not in text and '0.78 mm' in text
