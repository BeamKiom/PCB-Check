"""ปุ่ม B: จัดเส้นใหม่ทั้งบอร์ดด้วย Freerouting (spec 4.4)"""
import json

from shapely.geometry import box as rect

from pcb_checker.board import Board, Piece
import os
import sys
import time
from pathlib import Path

import pytest

from pcb_checker.reroute import (freerouting_cmd, net_widths, read_layout, read_ses, reroute_options, run_freerouting,
                                 write_dsn)
from pcb_checker.rules import Limits, required_width

LIMITS = Limits.load()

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
    assert [len(o) for o in lay.outline] == [5] and lay.vias == 0 and lay.areas == 0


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


def test_power_net_width_from_current_capped_by_pad():
    w = net_widths(read_layout(design(*PSU)), {'VIN': 6, 'GND': 1}, LIMITS)
    assert w['VIN'] == pytest.approx(8 * U)  # ต้องการ 3.56 mm แต่ pad กว้าง 2.03 mm
    assert w['GND'] == pytest.approx(required_width(1, LIMITS))


def test_signal_net_keeps_old_width_at_least_025():
    lay = read_layout(design(*PSU, track('2', .6, '+5V', (15, 15), (10, 15)), track('2', .1, 'GND', (5, 10), (8, 10))))
    w = net_widths(lay, {}, LIMITS)
    assert w['+5V'] == pytest.approx(.6) and w['GND'] == pytest.approx(.25) and w['VIN'] == pytest.approx(.25)


def test_dsn_uses_safe_names_and_maps_back():
    thai = [lib('J1', 'DC', pad(5, 5, 'ไฟ "เข้า" 12V', '1'), pad(5, 10, 'GND', '2')),
            lib('U2', 'X', pad(15, 5, 'ไฟ "เข้า" 12V', '1'), pad(15, 10, 'GND', '2'))]
    lay = read_layout(design(*thai))
    text, names = write_dsn(lay, ['bottom'], net_widths(lay, {}, LIMITS), .4)
    assert 'ไฟ' not in text and '"เข้า"' not in text
    assert sorted(names.values()) == ['GND', 'ไฟ "เข้า" 12V']
    assert '(boundary' in text and '(layer B.Cu' in text and 'F.Cu' not in text


SES = """(session b.ses
  (routes
    (resolution um 10)
    (network_out
      (net N1
        (wire (path B.Cu 20000 0 0 100000 0))
      )
      (net N2
        (wire (path B.Cu 5000 0 -50000 30000 -50000 30000 -60000))
      )
    )
  )
)"""


def test_ses_round_trip_keeps_names_and_widths():
    wires, vias = read_ses(SES, {'N1': 'ไฟ 12V', 'N2': 'GND'})
    assert vias == []
    assert wires[0] == ('bottom', pytest.approx(2.0), [(0, 0), (10, 0)], 'ไฟ 12V')
    assert wires[1][3] == 'GND' and len(wires[1][2]) == 3 and wires[1][1] == pytest.approx(.5)


def test_timeout_returns_none_and_stops(tmp_path):
    slow = tmp_path / 'slow.py'
    slow.write_text('import time\ntime.sleep(30)\n')
    begin = time.monotonic()
    assert run_freerouting('(pcb x)', [sys.executable, str(slow)], timeout=1) is None
    assert time.monotonic() - begin < 10


def test_freerouting_cmd_from_env(monkeypatch, tmp_path):
    monkeypatch.delenv('PCB_FREEROUTING', raising=False)
    assert freerouting_cmd() is None
    jar = tmp_path / 'fr.jar'
    jar.write_bytes(b'')
    monkeypatch.setenv('PCB_FREEROUTING', str(jar))
    assert freerouting_cmd() == ['java', '-jar', str(jar)]


@pytest.mark.skipif(not os.environ.get('PCB_FREEROUTING'), reason='ไม่มี Freerouting ในเครื่องนี้')
def test_real_freerouting_routes_small_board():
    lay = read_layout(design(*PSU))
    text, names = write_dsn(lay, ['bottom'], net_widths(lay, {'VIN': 1}, LIMITS), .4)
    ses = run_freerouting(text, freerouting_cmd(), timeout=60, neck=.25)
    assert ses is not None
    wires, _ = read_ses(ses, names)
    assert {'VIN', 'GND'} <= {w[3] for w in wires}


# ---------- Task 3: ใส่ลายใหม่ลง Gerber และตรวจซ้ำ ----------
from pcb_checker import reroute as rr  # noqa: E402
from pcb_checker.easyeda import _offset, apply_design, read_design  # noqa: E402
from test_widen import make_zip, open_zip, traces  # noqa: E402

SQUARE = [(0, 0, 20, 0), (20, 0, 20, 20), (20, 20, 0, 20), (0, 20, 0, 0)]
SPOTS = [(5, 5, 'VIN'), (5, 10, 'GND'), (15, 5, 'VIN'), (15, 10, 'GND'), (15, 15, '+5V')]
OLD = [track('2', .5, 'VIN', (5, 5), (15, 5)), track('2', .5, 'GND', (5, 10), (15, 10))]


def psu_board(tmp_path, extra=()):
    pads = [('pad', x, y, 8 * U, None) for x, y, _ in SPOTS]
    data = make_zip(top=pads, bottom=pads + [('line', 5, 5, 15, 5, .5, None), ('line', 5, 10, 15, 10, .5, None)],
                    pth=[(x, y, 1) for x, y, _ in SPOTS], outline=SQUARE)
    js = design(*PSU, *OLD, *extra)
    (tmp_path / 'd.json').write_bytes(js)
    d = read_design(tmp_path / 'd.json')
    board = open_zip(data, tmp_path)
    apply_design(board, d)
    return data, board, d, read_layout(js)


def fake_ses(wires):
    """wires: (กว้าง, [(x, y)] พิกัดบอร์ด, ชื่อแทนใน DSN) แปลงเป็นพิกัดไฟล์โปรเจกต์ หน่วย 0.1 um"""
    c = lambda x, y: f'{(x + OX * U) * 10000:.0f} {(y - OY * U) * 10000:.0f}'
    nets = {}
    for w, pts, net in wires:
        nets.setdefault(net, []).append(f'(wire (path B.Cu {w * 10000:.0f} ' + ' '.join(c(*p) for p in pts) + '))')
    body = '\n'.join(f'(net {n}\n' + '\n'.join(ws) + ')' for n, ws in nets.items())
    return f'(session b (routes (resolution um 10) (network_out\n{body})))'


# ชื่อแทนเรียงตามชื่อเส้น: N1 = +5V, N2 = GND, N3 = VIN
GOOD = [(2.0, [(5, 5), (5, 7), (15, 7), (15, 5)], 'N3'), (.5, [(5, 10), (15, 10)], 'N2')]


def test_replace_tracks_removes_old_and_adds_new_keeping_pads(tmp_path):
    data, board, d, lay = psu_board(tmp_path)
    dx, dy = _offset(board, d)
    wires, _ = rr.read_ses(fake_ses(GOOD), {'N2': 'GND', 'N3': 'VIN'})
    wires = [(l, w, [(x + dx, y + dy) for x, y in pts], n) for l, w, pts, n in wires]
    new_zip, lost = rr.replace_tracks(data, board, lay, wires, (dx, dy))
    assert lost == []
    new = open_zip(new_zip, tmp_path, 'new.zip')
    apply_design(new, d)
    widths = sorted(round(p.width, 2) for p in new.pieces if p.kind == 'trace')
    assert .5 in widths and 2.0 in widths and widths.count(.5) == 1  # VIN เดิม 0.5 หายไป เหลือ GND ใหม่ 0.5
    assert len([p for p in new.pieces if p.kind == 'pad']) == len([p for p in board.pieces if p.kind == 'pad'])


def test_unmatched_old_track_is_reported(tmp_path):
    data, board, d, lay = psu_board(tmp_path, [track('2', .3, '+5V', (15, 15), (10, 15))])
    new_zip, lost = rr.replace_tracks(data, board, lay, [], _offset(board, d))
    assert len(lost) == 1 and '+5V' in lost[0]


def test_reroute_reports_unrouted_net_and_gives_no_zip(tmp_path, monkeypatch):
    data, board, d, lay = psu_board(tmp_path)
    monkeypatch.setattr(rr, 'run_freerouting', lambda *a, **k: fake_ses(GOOD[:1]))
    out = rr.reroute(data, board, d, lay, {'VIN': 1}, 'bottom', LIMITS, ['x'])
    assert out.unrouted == ['GND'] and out.zip_bytes is None and out.problems


def test_reroute_timeout_is_reported(tmp_path, monkeypatch):
    data, board, d, lay = psu_board(tmp_path)
    monkeypatch.setattr(rr, 'run_freerouting', lambda *a, **k: None)
    out = rr.reroute(data, board, d, lay, {'VIN': 1}, 'bottom', LIMITS, ['x'])
    assert out.zip_bytes is None and 'Freerouting' in out.problems[0]


def test_reroute_widens_power_after_routing(tmp_path, monkeypatch):
    data, board, d, lay = psu_board(tmp_path)
    monkeypatch.setattr(rr, 'run_freerouting', lambda *a, **k: fake_ses(GOOD))
    out = rr.reroute(data, board, d, lay, {'VIN': 3}, 'bottom', LIMITS, ['x'])
    assert out.problems == [] and out.zip_bytes and out.unrouted == []
    new = open_zip(out.zip_bytes, tmp_path, 'new.zip')
    apply_design(new, d)
    assert max(p.width for p in traces(new, 'VIN', 'bottom')) >= required_width(3, LIMITS) - .005


def test_verify_rejects_new_route_closer_than_fix_gap(tmp_path, monkeypatch):
    data, board, d, lay = psu_board(tmp_path)
    close = [(1.6, [(5, 5), (5, 8), (15, 8), (15, 5)], 'N3'), GOOD[1]]  # ปลายเส้นห่าง pad GND 0.18 mm
    monkeypatch.setattr(rr, 'run_freerouting', lambda *a, **k: fake_ses(close))
    out = rr.reroute(data, board, d, lay, {}, 'bottom', LIMITS, ['x'])
    assert out.zip_bytes is None and any('ชิด' in p for p in out.problems)


def test_verify_rejects_route_narrower_than_asked(tmp_path, monkeypatch):
    data, board, d, lay = psu_board(tmp_path)
    thin = [(.15, GOOD[0][1], 'N3'), GOOD[1]]
    monkeypatch.setattr(rr, 'run_freerouting', lambda *a, **k: fake_ses(thin))
    out = rr.reroute(data, board, d, lay, {'VIN': 1}, 'bottom', LIMITS, ['x'])
    assert out.zip_bytes is None and any('แคบ' in p for p in out.problems)


def test_old_trace_missing_from_design_is_rejected(tmp_path, monkeypatch):
    """Gerber มีลายที่ไฟล์โปรเจกต์ไม่มี (export คนละครั้ง) ลบไม่ได้ จึงต้องไม่ให้โหลด"""
    pads = [('pad', x, y, 8 * U, None) for x, y, _ in SPOTS]
    data = make_zip(top=pads, bottom=pads + [('line', 5, 5, 15, 5, .5, None), ('line', 5, 10, 15, 10, .5, None),
                                             ('line', 15, 15, 12, 15, .5, None)],
                    pth=[(x, y, 1) for x, y, _ in SPOTS], outline=SQUARE)
    _, _, d, lay = psu_board(tmp_path)
    board = open_zip(data, tmp_path, 'extra.zip')
    apply_design(board, d)
    monkeypatch.setattr(rr, 'run_freerouting', lambda *a, **k: fake_ses(GOOD))
    out = rr.reroute(data, board, d, lay, {}, 'bottom', LIMITS, ['x'])
    assert out.zip_bytes is None and any('ลายเดิม' in p for p in out.problems)


def test_track_matching_allows_export_rounding(tmp_path):
    """ไฟล์โปรเจกต์กับ Gerber ของ EasyEDA เลื่อนกันได้ราว 0.003 mm (เจอในบอร์ด Geo จริง)"""
    data, board, d, lay = psu_board(tmp_path)
    dx, dy = _offset(board, d)
    _, lost = rr.replace_tracks(data, board, lay, [], (dx + .004, dy - .004))
    assert lost == []
