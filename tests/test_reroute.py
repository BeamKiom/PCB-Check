"""ปุ่ม B: จัดเส้นใหม่ทั้งบอร์ดด้วย Freerouting (spec 4.4)"""
import json

from shapely.geometry import box as rect

from pcb_checker.board import Board, Piece
from pcb_checker.reroute import read_layout, reroute_options

U, OX, OY = 0.254, 4000, 3000


def at(x, y):
    return f'{OX + x / U}~{OY - y / U}'


def pad(x, y, net, num, layer='11', size=8, hole=.5):
    return f'PAD~ELLIPSE~{at(x, y)}~{size}~{size}~{layer}~{net}~{num}~{hole / U if layer == "11" else 0}~~0~g~0~~Y'


def lib(ref, value, *pads):
    texts = [f'TEXT~N~0~0~1~0~0~3~~4~{value}~M 0 0~~g', f'TEXT~P~0~0~1~0~0~3~~4~{ref}~M 0 0~~g']
    return '#@$'.join([f'LIB~0~0~package`X`~0~~g~1', *texts, *pads])


def track(layer, width, net, *pts):
    return f'TRACK~{width / U}~{layer}~{net}~' + ' '.join(f'{OX + x / U} {OY - y / U}' for x, y in pts) + '~g~0'


OUTLINE = track('10', .1, '', (0, 0), (20, 0), (20, 20), (0, 20), (0, 0))


def design(*shapes):
    return json.dumps({'head': {'docType': '3'}, 'shape': [OUTLINE, *shapes]}).encode()


PSU = [lib('J1', 'DC', pad(5, 5, 'VIN', '1'), pad(5, 10, 'GND', '2')),
       lib('U2', 'LM7805', pad(15, 5, 'VIN', '1'), pad(15, 10, 'GND', '2'), pad(15, 15, '+5V', '3'))]


def plain_board(regions=()):
    pieces = [Piece('bottom', 'pad', rect(0, 0, 1, 1))] + [Piece('bottom', 'region', r) for r in regions]
    return Board(pieces, [])


def test_read_layout_finds_pads_tracks_and_outline():
    lay = read_layout(design(*PSU, track('2', .5, 'VIN', (5, 5), (10, 5), (15, 5))))
    assert len(lay.pads) == 5 and {p.net for p in lay.pads} == {'VIN', 'GND', '+5V'}
    vin = [p for p in lay.pads if p.ref == 'U2' and p.number == '1'][0]
    j1 = [p for p in lay.pads if p.ref == 'J1' and p.number == '1'][0]
    assert round(vin.x - j1.x, 3) == 10 and round(vin.y - j1.y, 3) == 0
    assert vin.side == 'all' and round(vin.size, 2) == 2.03
    ((layer, width, pts, net),) = lay.tracks
    assert layer == 'bottom' and round(width, 3) == .5 and net == 'VIN' and len(pts) == 3
    assert len(lay.outline) == 5 and lay.vias == 0 and lay.areas == 0


def test_options_allow_small_through_hole_board():
    opts = reroute_options(plain_board(), read_layout(design(*PSU, track('2', .5, 'VIN', (5, 5), (15, 5)))))
    assert opts['reason'] is None and opts['layers'] == ['bottom', 'top'] and opts['blocked'] == {}
    assert opts['default'] == 'bottom'


def test_options_block_board_with_copper_area():
    opts = reroute_options(plain_board([rect(2, 2, 4, 4)]), read_layout(design(*PSU)))
    assert 'พื้นทองแดง' in opts['reason']


def test_options_block_more_than_30_nets():
    many = [lib(f'R{i}', '1k', pad(1 + i % 6 * 3, 1 + i // 6 * 3, f'N{i}', '1')) for i in range(31)]
    assert '30' in reroute_options(plain_board(), read_layout(design(*many)))['reason']


def test_options_block_board_with_via():
    via = f'VIA~{at(8, 8)}~2.4~GND~0.6~g~0'
    assert 'via' in reroute_options(plain_board(), read_layout(design(*PSU, via)))['reason']


def test_options_block_layer_with_smd_pads_on_other_side():
    smd = lib('U3', 'AMS1117', pad(10, 15, '+5V', '1', layer='1', size=4))
    opts = reroute_options(plain_board(), read_layout(design(*PSU, smd)))
    assert opts['layers'] == ['top'] and 'U3' in opts['blocked']['bottom'] and opts['default'] == 'top'


def test_default_layer_is_the_one_old_tracks_use():
    lay = read_layout(design(*PSU, track('1', .5, 'VIN', (5, 5), (15, 5)), track('2', .5, 'GND', (5, 10), (7, 10))))
    assert reroute_options(plain_board(), lay)['default'] == 'top'
