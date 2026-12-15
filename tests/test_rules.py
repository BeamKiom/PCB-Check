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


# ---- รับได้กี่ A, ช่วงแคบผิดปกติ, ค่าที่เดา ----
from pathlib import Path  # noqa: E402

from pcb_checker.keywords import keyword_rule  # noqa: E402
from pcb_checker.rules import capacity, max_current  # noqa: E402

SAMPLES = Path(__file__).resolve().parent.parent / 'samples'
SAMPLE_BOARDS = ['easyeda', 'kicad_old', 'kicad_x2/x2ap', 'kicad_x2/nox2noap',
                 'easyeda/Gerber_Geo_PCB_Geo_2026-12-13.zip',
                 'easyeda/Gerber_Mini-Borad-V5_PCB_mini-V5-Update-Route_2026-12-13.zip',
                 'easyeda/Gerber_Power-Supply_PCB_Power-Supply_2026-12-13.zip']


def neck(make_board, length):
    a = 8 + length
    return read_board(make_board(top=[('line', 2, 5, 8, 5, 2, 'VIN'), ('line', 8, 5, a, 5, .4, 'VIN'),
                                      ('line', a, 5, a + 6, 5, 2, 'VIN')]))


def test_max_current_inverts_required_width():
    for w in (0.25, 0.8, 2.0):
        assert required_width(max_current(w, L), L) == pytest.approx(w, rel=1e-6)
    assert max_current(2.0, L) == pytest.approx(4.0, abs=0.5)


def test_capacity_uses_narrowest_long_trace(make_board):
    w, amps = capacity(neck(make_board, 3), 'VIN', L)
    assert w == pytest.approx(.4, abs=.01) and amps == pytest.approx(max_current(w, L))
    assert capacity(neck(make_board, .5), 'vin', L)[0] == pytest.approx(2, abs=.01)
    assert capacity(neck(make_board, 3), 'GND', L) is None


def test_narrow_spot_found(make_board):
    r = check_board(neck(make_board, 4), {}, L, rails=("VIN",))  # หัวมนของลาย 2 mm กินคอไปข้างละ 1 mm
    assert rules(r) == ['narrow_spot']
    i = r.issues[0]
    assert i.measured == pytest.approx(.4, abs=.01) and i.required == pytest.approx(2, abs=.01)
    assert i.text == 'VIN ด้านบน มีช่วงแคบ 0.40 mm ขณะที่ส่วนใหญ่กว้าง 2.00 mm'


def test_short_neck_ignored(make_board):
    assert not check_board(neck(make_board, .5), {}, L, rails=('VIN',)).issues


def test_narrow_spot_only_on_rails(make_board):
    assert not check_board(neck(make_board, 4), {}, L).issues


def test_guessed_text_says_expected(make_board):
    board = read_board(make_board(top=[('line', 5, 5, 15, 5, 0.254, 'VIN')]))
    r = check_board(board, {'VIN': 2}, L, guessed={'VIN'})
    assert r.issues[0].guessed and r.issues[0].text.startswith('คาดว่า') and '~2 A' in r.issues[0].text
    ok = check_board(board, {'VIN': .3}, L, guessed={'VIN'})
    assert ok.passed[0].startswith('คาดว่า') and '~0.3 A' in ok.passed[0]
    plain = check_board(board, {'VIN': 2}, L)
    assert not plain.issues[0].guessed and 'คาดว่า' not in plain.issues[0].text


@pytest.mark.parametrize('name', SAMPLE_BOARDS)
def test_samples_have_no_narrow_spot(name):
    if not (SAMPLES / name).exists():
        pytest.skip('ไม่มีไฟล์ตัวอย่างนี้')
    board = read_board(SAMPLES / name)
    rails = tuple(n for n in board.net_names if keyword_rule(n) != 'signal')
    assert not [i.text for i in check_board(board, {}, L, rails=rails).issues if i.rule == 'narrow_spot']


def test_thin_trace_inside_wide_rail_is_not_a_narrow_spot(make_board):
    board = read_board(make_board(top=[('line', 2, 5, 16, 5, 2, 'VIN'), ('line', 4, 5, 9, 5, .25, 'VIN')]))
    assert not check_board(board, {}, L, rails=('VIN',)).issues


def test_samples_every_net_as_rail_has_no_narrow_spot():
    """Gerber ตัวอย่างไม่มีชื่อเส้น จึงตั้งชื่อทุกกลุ่มทองแดงแล้วตรวจทุกเส้น ซึ่งเข้มกว่าตรวจแค่เส้นไฟ"""
    board = read_board(SAMPLES / 'kicad_old')
    for p in board.pieces:
        board.group_names[p.group] = f'G{p.group}'
    assert not [i.text for i in check_board(board, {}, L, rails=tuple(board.net_names)).issues if i.rule == 'narrow_spot']
