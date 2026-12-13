import shutil
import zipfile

import pytest

from pcb_checker.reader import BoardReadError, read_board


def test_reads_width_net_and_layer(make_board):
    b = read_board(make_board(top=[('line', 5, 5, 10, 5, 0.254, '+12V')]))
    (p,) = b.pieces
    assert (p.layer, p.net, p.width) == ('top', '+12V', pytest.approx(0.254))
    assert p.shape.bounds == pytest.approx((4.873, 4.873, 10.127, 5.127), abs=0.01)


def test_inch_files_become_mm(make_board):
    b = read_board(make_board(top=[('line', 0.1, 0.1, 0.2, 0.1, 0.01, None)], outline=None, unit='IN'))
    assert b.pieces[0].width == pytest.approx(0.254)


def test_clear_polarity_cuts_copper(make_board):
    b = read_board(make_board(top=[('rect', 2, 2, 10, 10, None, 'D'), ('rect', 4, 4, 2, 2, None, 'C')]))
    assert sum(p.shape.area for p in b.pieces) == pytest.approx(96)


def test_nc_is_not_a_net_name(make_board):
    b = read_board(make_board(top=[('pad', 5, 5, 1, 'N/C')]))
    assert b.pieces[0].net is None


def test_drill_plating_from_file_name(make_board):
    b = read_board(make_board(top=[('pad', 5, 5, 2, None)], pth=[(5, 5, 1)], npth=[(10, 10, 3)]))
    assert sorted((h.diameter, h.plated) for h in b.holes) == [(1, True), (3, False)]


def test_zip_with_files_in_subfolder(make_board, tmp_path):
    d = make_board(top=[('pad', 5, 5, 1, 'A')])
    z = tmp_path / 'b.zip'
    with zipfile.ZipFile(z, 'w') as f:
        for p in d.iterdir():
            f.write(p, f'gerber/{p.name}')
        f.writestr('readme.txt', 'hello')
    assert len(read_board(z).pieces) == 1


def test_thai_folder_name(make_board, tmp_path):
    d = make_board(top=[('pad', 5, 5, 1, 'A')])
    t = tmp_path / 'บอร์ดของฉัน'
    shutil.copytree(d, t)
    assert len(read_board(t).pieces) == 1


@pytest.mark.parametrize('name,data', [('x.zip', b'not a zip'), ('x.pdf', b'%PDF-1.4')])
def test_wrong_file_gives_thai_error(tmp_path, name, data):
    p = tmp_path / name
    p.write_bytes(data)
    with pytest.raises(BoardReadError, match='Gerber'):
        read_board(p)


def test_empty_zip_and_missing_file(tmp_path):
    p = tmp_path / 'e.zip'
    with zipfile.ZipFile(p, 'w') as f:
        f.writestr('a.txt', 'x')
    with pytest.raises(BoardReadError):
        read_board(p)
    with pytest.raises(BoardReadError, match='ไม่พบไฟล์'):
        read_board(tmp_path / 'none.zip')


def test_arc_goes_around_its_center(make_board):
    d = make_board(top=[('pad', 5, 5, .3, 'A')])
    f = d / 'b-F_Cu.gbr'
    arc = 'G75*\nG03*\nD10*\nX12000000Y10000000D02*\nX10000000Y12000000I-2000000J0D01*\nM02*'
    f.write_text(f.read_text().replace('M02*', arc))
    p = read_board(d).pieces[1]
    assert p.center.length == pytest.approx(3.1416, abs=.01)
    assert p.width == pytest.approx(.3)


def test_two_boards_in_one_folder_is_refused(make_board):
    d = make_board(top=[('pad', 5, 5, 1, 'A')])
    shutil.copy(d / 'b-F_Cu.gbr', d / 'c-F_Cu.gbr')
    with pytest.raises(BoardReadError, match='หลายไฟล์'):
        read_board(d)


def test_easyeda_names(make_board):
    d = make_board(top=[('pad', 5, 5, 2, None)], pth=[(5, 5, 1)], npth=[(9, 9, 1)])
    for a, b in {'b-F_Cu.gbr': 'Gerber_TopLayer.GTL', 'b-B_Cu.gbr': 'Gerber_BottomLayer.GBL',
                 'b-Edge_Cuts.gbr': 'Gerber_BoardOutlineLayer.GKO', 'b-PTH.drl': 'Drill_PTH_Through.DRL',
                 'b-NPTH.drl': 'Drill_NPTH_Through.DRL'}.items():
        (d / a).rename(d / b)
    b = read_board(d)
    assert len(b.pieces) == 1 and b.outline and sorted(h.plated for h in b.holes) == [False, True]
