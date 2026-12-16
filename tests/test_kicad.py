import pytest

from pcb_checker.easyeda import DesignReadError, Pin, apply_design
from pcb_checker.kicad import read_kicad
from pcb_checker.reader import read_board


def test_rotated_pad_position(tmp_path):
    f = tmp_path / 'a.kicad_pcb'
    f.write_text('(kicad_pcb (footprint "x" (at 10 20 90) (property "Reference" "U1") (property "Value" "LM7805")'
                 ' (pad "1" thru_hole rect (at 1 0) (layers "*.Cu") (net 1 "VIN") (pinfunction "VI"))))')
    d = read_kicad(f)
    assert d.anchors == [pytest.approx((10, -19))]
    assert d.pins == {'VIN': [Pin('U1', '1', 'LM7805', 'VI')]}


def test_not_a_kicad_file(tmp_path):
    f = tmp_path / 'a.kicad_pcb'
    f.write_text('{"head": {}}')
    with pytest.raises(DesignReadError, match='ไม่ใช่ .kicad_pcb'):
        read_kicad(f)


def test_old_module_format_and_net_numbers(tmp_path):
    f = tmp_path / 'b.kicad_pcb'
    f.write_text('(kicad_pcb (net 0 "") (net 3 "+5V")'
                 ' (module R_0805 (layer F.Cu) (at 5 5 180) (fp_text reference R1 (at 0 0)) (fp_text value 1k (at 0 0))'
                 '  (pad 1 smd rect (at 1 0) (size 1 1.2) (layers F.Cu F.Paste) (net 3 +5V)))'
                 ' (segment (start 0 0) (end 2 0) (width 0.25) (layer B.Cu) (net 3))'
                 ' (via (at 3 3) (size 0.6) (drill 0.3) (layers F.Cu B.Cu) (net 3)))')
    d = read_kicad(f)
    assert d.pins == {'+5V': [Pin('R1', '1', '1k')]}
    assert d.anchors == [pytest.approx((4, -5)), pytest.approx((3, -3))]
    assert (1, 0, ('bottom',), '+5V') in [(pytest.approx(x), pytest.approx(y), l, n) for x, y, l, n in d.marks]
    assert d.boxes['R1'] == pytest.approx((3.4, -5.6, 4.6, -4.4))


def test_names_gerber_from_kicad_pcb(make_board, tmp_path):
    """ไฟล์ .kicad_pcb ที่ footprint หมุน 90° กับ Gerber ที่แกน y กลับด้าน ต้องตั้งชื่อเส้นได้ตรง"""
    pads = [(10, 7.54), (10, 5), (10, 2.46), (4, 12), (6.54, 12)]
    folder = make_board(top=[('pad', x, y, 1, None) for x, y in pads], bottom=[('pad', x, y, 1, None) for x, y in pads],
                        pth=[(x, y, .6) for x, y in pads], outline=None)
    f = tmp_path / 'c.kicad_pcb'
    f.write_text('(kicad_pcb'
                 ' (footprint "TO-220" (at 10 -5 90) (property "Reference" "U2") (property "Value" "LM7805")'
                 '  (pad "1" thru_hole circle (at 2.54 0) (size 1 1) (layers "*.Cu") (net 1 "VIN"))'
                 '  (pad "2" thru_hole circle (at 0 0) (size 1 1) (layers "*.Cu") (net 2 "GND"))'
                 '  (pad "3" thru_hole circle (at -2.54 0) (size 1 1) (layers "*.Cu") (net 3 "+5V")))'
                 ' (footprint "Jack" (at 4 -12) (property "Reference" "J1") (property "Value" "DC-005")'
                 '  (pad "1" thru_hole circle (at 0 0) (size 1 1) (layers "*.Cu") (net 1 "VIN"))'
                 '  (pad "2" thru_hole circle (at 2.54 0) (size 1 1) (layers "*.Cu") (net 2 "GND"))))')
    board = read_board(folder)
    apply_design(board, read_kicad(f))
    assert board.net_names == ['+5V', 'GND', 'VIN']
    assert board.part_boxes['U2'] == pytest.approx((9.5, 1.96, 10.5, 8.04))


def test_matches_kicad_gerber_sample():
    """ไฟล์ KiCad จริงคู่กับ Gerber ใน samples/kicad_old (มี footprint หมุนและอยู่ด้านล่าง)"""
    from pathlib import Path
    folder = Path(__file__).resolve().parent.parent / 'samples' / 'kicad_old'
    board = read_board(folder)
    apply_design(board, read_kicad(folder / 'chibi_2024.kicad_pcb'))
    assert {'GND', '+5V', '+3V3'} <= set(board.net_names) and len(board.net_names) >= 100
    bottom = [p for p in board.pieces if p.layer == 'bottom' and p.kind == 'pad']
    assert all(board.net_of(p) for p in bottom)
    assert len(board.part_boxes) > 50


def test_file_with_bom_is_read(tmp_path):
    f = tmp_path / 'bom.kicad_pcb'
    f.write_text('﻿(kicad_pcb (footprint "x" (at 0 0) (property "Reference" "R1") (property "Value" "1k")'
                 ' (pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu") (net 1 "A"))))', encoding='utf-8')
    assert read_kicad(f).pins == {'A': [Pin('R1', '1', '1k')]}


def test_kicad_pin_position_rotated(tmp_path):
    f = tmp_path / 'a.kicad_pcb'
    f.write_text('(kicad_pcb (footprint "x" (at 10 20 90) (property "Reference" "U1") (property "Value" "LM7805")'
                 ' (pad "1" thru_hole rect (at 1 0) (layers "*.Cu") (net 1 "VIN") (pinfunction "VI"))))')
    assert read_kicad(f).pins['VIN'][0].at == pytest.approx((10, -19))
