from pcb_checker.reader import read_board


def groups(b):
    return [p.group for p in b.pieces]


def test_touching_pieces_join_and_separate_ones_do_not(make_board):
    b = read_board(make_board(top=[('line', 5, 5, 10, 5, .3, None), ('pad', 10, 5, 1, None), ('pad', 15, 5, 1, None)]))
    a, c, d = groups(b)
    assert a == c != d


def test_plated_hole_joins_layers_npth_does_not(make_board):
    pads = [('pad', 5, 5, 2, None)]
    b = read_board(make_board(top=pads, bottom=pads, pth=[(5, 5, 1)]))
    assert len(set(groups(b))) == 1
    (make_board(top=pads) / 'b-PTH.drl').unlink()
    b = read_board(make_board(top=pads, bottom=pads, npth=[(5, 5, 1)]))
    assert len(set(groups(b))) == 2


def test_net_name_spreads_and_can_be_set_by_click(make_board):
    b = read_board(make_board(top=[('line', 5, 5, 10, 5, .3, 'VIN'), ('pad', 10, 5, 1, None), ('pad', 15, 5, 1, None)]))
    assert b.net_of(b.pieces[1]) == 'VIN'
    assert b.name_net_at(15, 5, 'top', '+5V')
    assert b.net_of(b.pieces[2]) == '+5V'
    assert not b.name_net_at(1, 1, 'top', 'X')
