"""ปุ่ม A: ขยายเส้นไฟที่แคบใน Gerber โดยตรง (spec 4.4)"""
import io
import zipfile

import pytest

from conftest import drill, gerber
from pcb_checker.reader import read_board
from pcb_checker.rules import Limits, required_width
from pcb_checker.widen import widen

LIMITS = Limits.load()
BOX = [(0, 0, 30, 0), (30, 0, 30, 20), (30, 20, 0, 20), (0, 20, 0, 0)]


def make_zip(top=(), bottom=(), pth=(), npth=(), outline=BOX, top_text=None):
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w') as z:
        z.writestr('b-F_Cu.gbr', top_text or gerber(top))
        z.writestr('b-B_Cu.gbr', gerber(bottom))
        if outline:
            z.writestr('b-Edge_Cuts.gbr', gerber([('line', *o, 0.05, None) for o in outline]))
        if pth:
            z.writestr('b-PTH.drl', drill(pth))
        if npth:
            z.writestr('b-NPTH.drl', drill(npth))
    return out.getvalue()


def open_zip(data, tmp_path, name='b.zip'):
    path = tmp_path / name
    path.write_bytes(data)
    return read_board(path)


def traces(board, net, layer='top'):
    return [p for p in board.pieces if p.kind == 'trace' and p.layer == layer and board.net_of(p) == net]


def gap(board, a, b, layer='top'):
    return min(p.shape.distance(q.shape) for p in board.pieces for q in board.pieces
               if p.layer == q.layer == layer and board.net_of(p) == a and board.net_of(q) == b)


NEED3 = required_width(3, LIMITS)


def test_lone_thin_power_line_is_widened_to_need(tmp_path):
    data = make_zip(top=[('line', 5, 10, 25, 10, 0.25, 'VIN')])
    out = widen(data, open_zip(data, tmp_path), {'VIN': 3}, LIMITS)
    new = open_zip(out.zip_bytes, tmp_path, 'new.zip')
    assert min(p.width for p in traces(new, 'VIN')) >= NEED3 - .005
    assert out.short == [] and len(out.changed) == 1 and out.changed[0].net == 'VIN'


def test_line_next_to_other_net_stops_at_fix_gap(tmp_path):
    # ขอบถึงขอบห่าง 1.0 mm: ขยายได้ถึงห่าง 0.3 mm เท่านั้น
    data = make_zip(top=[('line', 5, 10, 25, 10, 0.25, 'VIN'), ('line', 5, 11.25, 25, 11.25, 0.25, 'GND')])
    out = widen(data, open_zip(data, tmp_path), {'VIN': 6}, LIMITS)
    new = open_zip(out.zip_bytes, tmp_path, 'new.zip')
    assert gap(new, 'VIN', 'GND') >= LIMITS.fix_gap_mm - .005
    assert len(out.short) == 1 and out.short[0].got < out.short[0].need
    assert out.short[0].got > 0.25


def test_already_close_line_is_not_made_narrower(tmp_path):
    data = make_zip(top=[('line', 5, 10, 25, 10, 0.25, 'VIN'), ('line', 5, 10.4, 25, 10.4, 0.25, 'GND')])
    out = widen(data, open_zip(data, tmp_path), {'VIN': 3}, LIMITS)
    new = open_zip(out.zip_bytes, tmp_path, 'new.zip')
    assert min(p.width for p in traces(new, 'VIN')) == pytest.approx(0.25, abs=.005)
    assert gap(new, 'VIN', 'GND') == pytest.approx(0.15, abs=.005)
    assert out.changed == [] and len(out.short) == 1


def test_unknown_current_net_is_untouched(tmp_path):
    data = make_zip(top=[('line', 5, 10, 25, 10, 0.25, '+5V')])
    out = widen(data, open_zip(data, tmp_path), {'+5V': None}, LIMITS)
    new = open_zip(out.zip_bytes, tmp_path, 'new.zip')
    assert traces(new, '+5V')[0].width == pytest.approx(0.25, abs=.005)
    assert any('+5V' in u for u in out.untouched)


def test_other_files_are_byte_identical(tmp_path):
    data = make_zip(top=[('line', 5, 10, 25, 10, 0.25, 'VIN')], bottom=[('line', 5, 5, 25, 5, 0.3, 'GND')],
                    pth=[(5, 15, 1)])
    out = widen(data, open_zip(data, tmp_path), {'VIN': 3}, LIMITS)
    old, new = zipfile.ZipFile(io.BytesIO(data)), zipfile.ZipFile(io.BytesIO(out.zip_bytes))
    assert sorted(old.namelist()) == sorted(new.namelist())
    for name in old.namelist():
        same = old.read(name) == new.read(name)
        assert same == (name != 'b-F_Cu.gbr'), name


def test_copper_region_of_other_net_blocks_widening(tmp_path):
    # พื้นทองแดง GND เริ่มห่างขอบเส้น 0.6 mm
    data = make_zip(top=[('line', 5, 10, 25, 10, 0.25, 'VIN'), ('rect', 3, 10.725, 24, 6, 'GND', 'D')])
    out = widen(data, open_zip(data, tmp_path), {'VIN': 6}, LIMITS)
    new = open_zip(out.zip_bytes, tmp_path, 'new.zip')
    region = [p for p in new.pieces if p.kind == 'region']
    assert min(t.shape.distance(r.shape) for t in traces(new, 'VIN') for r in region) >= LIMITS.fix_gap_mm - .005
    assert out.short


def test_split_draw_command_changed_once(tmp_path):
    # ช่อง clear ตัดเส้นเดียวเป็นสองชิ้น แต่เป็นคำสั่งวาดเดียว
    data = make_zip(top=[('line', 5, 10, 25, 10, 0.25, 'VIN'), ('rect', 14, 9, 0.2, 2, None, 'C')])
    board = open_zip(data, tmp_path)
    assert len([p for p in board.pieces if p.kind == 'trace']) == 2
    board.group_names = {p.group: 'VIN' for p in board.pieces}
    out = widen(data, board, {'VIN': 3}, LIMITS)
    assert len(out.changed) == 1


def test_hole_and_edge_keep_their_gaps(tmp_path):
    # เส้นห่างขอบล่าง 1 mm, รู NPTH ข้างบนห่าง 1 mm
    data = make_zip(top=[('line', 5, 1.125, 25, 1.125, 0.25, 'VIN')], npth=[(15, 2.25 + .5, 1)])
    out = widen(data, open_zip(data, tmp_path), {'VIN': 6}, LIMITS)
    new = open_zip(out.zip_bytes, tmp_path, 'new.zip')
    vin = traces(new, 'VIN')
    assert min(p.shape.distance(new.outline) for p in vin) >= LIMITS.edge_gap_mm - .005
    assert min(p.shape.distance(h.shape) for p in vin for h in new.holes) >= LIMITS.npth_hole_gap_mm - .005
    assert out.short


ARC = """%FSLAX46Y46*%
%MOMM*%
%LPD*%
%ADD10C,0.25*%
G01*
%TO.N,VIN*%
D10*
X5000000Y10000000D02*
G75*
G03*
X15000000Y10000000I5000000J0D01*
G01*
%TD*%
M02*
"""


def test_narrow_arc_is_widened(tmp_path):
    data = make_zip(top_text=ARC)
    out = widen(data, open_zip(data, tmp_path), {'VIN': 3}, LIMITS)
    new = open_zip(out.zip_bytes, tmp_path, 'new.zip')
    assert min(p.width for p in traces(new, 'VIN')) >= NEED3 - .005


RECT = ARC.replace('%ADD10C,0.25*%', '%ADD10R,0.25X0.25*%').replace('G75*\nG03*\nX15000000Y10000000I5000000J0D01*\nG01*',
                                                                   'X15000000Y10000000D01*')


def test_non_round_aperture_is_reported_not_changed(tmp_path):
    data = make_zip(top_text=RECT)
    out = widen(data, open_zip(data, tmp_path), {'VIN': 3}, LIMITS)
    assert out.changed == [] and any('VIN' in u for u in out.untouched)
    assert zipfile.ZipFile(io.BytesIO(out.zip_bytes)).read('b-F_Cu.gbr') == zipfile.ZipFile(io.BytesIO(data)).read('b-F_Cu.gbr')


from pcb_checker.widen import verify_widened  # noqa: E402

PAIR = [('line', 5, 10, 25, 10, 0.25, 'VIN'), ('line', 5, 12.25, 25, 12.25, 0.25, 'GND')]


def test_widened_board_passes_verify(tmp_path):
    data = make_zip(top=PAIR)
    old = open_zip(data, tmp_path)
    out = widen(data, old, {'VIN': 6}, LIMITS)
    assert out.changed and verify_widened(old, out.zip_bytes, None, out, LIMITS) == []


def test_verify_catches_a_short(tmp_path):
    data = make_zip(top=PAIR)
    old = open_zip(data, tmp_path)
    out = widen(data, old, {'VIN': 6}, LIMITS)
    bad = make_zip(top=[('line', 5, 10, 25, 10, 5, 'VIN'), PAIR[1]])
    problems = verify_widened(old, bad, None, out, LIMITS)
    assert any('แตะกัน' in p for p in problems)


def test_verify_catches_a_new_close_spot(tmp_path):
    data = make_zip(top=PAIR)
    old = open_zip(data, tmp_path)
    out = widen(data, old, {'VIN': 6}, LIMITS)
    close = make_zip(top=[('line', 5, 10, 25, 10, 4.1, 'VIN'), PAIR[1]])  # ห่าง GND 0.075 mm
    assert any('ชิด' in p for p in verify_widened(old, close, None, out, LIMITS))


def test_verify_catches_width_not_written(tmp_path):
    data = make_zip(top=PAIR)
    old = open_zip(data, tmp_path)
    out = widen(data, old, {'VIN': 6}, LIMITS)
    assert any('กว้าง' in p for p in verify_widened(old, data, None, out, LIMITS))
