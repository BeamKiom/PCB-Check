import http.server
import io
import json
import os
import threading
import time
import zipfile

import pytest
from fastapi.testclient import TestClient

from pcb_checker import interpret
from web import app as web
from web import jobs

client = TestClient(web.app)


def zipped(folder):
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w') as z:
        for p in folder.iterdir():
            z.write(p, p.name)
    return out.getvalue()


def upload(data, **more):
    return client.post('/api/boards', files={'gerber': ('b.zip', data), **more})


@pytest.fixture(autouse=True)
def no_model(monkeypatch):
    monkeypatch.delenv('PCB_MODEL_URL', raising=False)


def test_upload_then_check(make_board):
    d = make_board(top=[('line', 5, 5, 15, 5, .254, '+12V'), ('line', 5, 10, 15, 10, .254, 'SDA')])
    b = upload(zipped(d)).json()
    assert b['roles'] == {'+12V': 'power', 'SDA': 'signal'} and b['roles_by'] == 'rules'
    assert list(b['capacity']) == ['+12V'] and b['guesses'] == {}  # Gerber X2 มีชื่อเส้น: รู้ความกว้างแต่ไม่เดากระแส
    assert b['bounds'] == pytest.approx([0, 0, 20, 20], abs=.1)
    (g,) = [int(g) for g, n in b['names'].items() if n == '+12V']
    r = client.post(f'/api/boards/{b["id"]}/check', json={'rails': [{'name': '+12V', 'groups': [g], 'amps': 2}]}).json()
    (i,) = r['issues']
    assert i['rule'] == 'power_width' and '0.25 mm' in i['text'] and '0.78 mm' in i['text'] and i['boxes']


def test_user_names_an_unnamed_net(make_board):
    b = upload(zipped(make_board(top=[('line', 5, 5, 15, 5, .254, None)]))).json()
    assert b['names'] == {}
    rail = {'name': 'ไฟเข้า', 'groups': [b['copper'][0]['group']], 'amps': 2}
    r = client.post(f'/api/boards/{b["id"]}/check', json={'rails': [rail]}).json()
    assert [i['net'] for i in r['issues']] == ['ไฟเข้า']


def test_rail_without_current_is_reported_as_not_checked(make_board):
    d = make_board(top=[('line', 5, 5, 15, 5, 1, '+12V'), ('line', 5, 10, 15, 10, .254, '+5V')])
    b = upload(zipped(d)).json()
    group = {n: int(g) for g, n in b['names'].items()}
    rails = [{'name': '+12V', 'groups': [group['+12V']], 'amps': 1}, {'name': '+5V', 'groups': [group['+5V']]}]
    r = client.post(f'/api/boards/{b["id"]}/check', json={'rails': rails}).json()
    assert r['issues'] == [] and any('+5V' in s for s in r['skipped'])


def test_bad_uploads():
    assert upload(b'hello').status_code == 400
    empty = io.BytesIO()
    zipfile.ZipFile(empty, 'w').close()
    assert 'ไม่พบชั้นทองแดง' in upload(empty.getvalue()).json()['detail']
    assert upload(b'0' * (web.MAX_UPLOAD + 1)).status_code == 413
    bomb = io.BytesIO()
    with zipfile.ZipFile(bomb, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('a.gtl', b'0' * (jobs.MAX_UNPACKED + 1))
    assert upload(bomb.getvalue()).status_code == 400


def test_bad_check_requests(make_board):
    assert client.post('/api/boards/nope/check', json={}).status_code == 404
    b = upload(zipped(make_board(top=[('line', 5, 5, 15, 5, 1, '+12V')]))).json()
    url = f'/api/boards/{b["id"]}/check'
    for amps in (0, -1, 1e9):
        assert client.post(url, json={'rails': [{'name': 'a', 'groups': [0], 'amps': amps}]}).status_code == 422
    same = [{'name': n, 'groups': [0], 'amps': 1} for n in ('VIN', 'vin ')]
    assert client.post(url, json={'rails': same}).status_code == 400


def test_old_boards_are_forgotten(monkeypatch):
    old, new = web._save(b'old'), web._save(b'new')
    web._boards[old] = time.monotonic() - web.KEEP_SECONDS - 1, b'old'
    web.forget_old()
    assert old not in web._boards and new in web._boards


def test_stuck_job_is_stopped():
    start = time.monotonic()
    with pytest.raises(jobs.JobError):
        jobs.run(time.sleep, 60, timeout=2)
    assert time.monotonic() - start < 20


def test_crashed_job_is_noticed_at_once():
    start = time.monotonic()
    with pytest.raises(jobs.JobError):
        jobs.run(os._exit, 3)
    assert time.monotonic() - start < 20


@pytest.fixture
def model(monkeypatch):
    """เซิร์ฟเวอร์โมเดลปลอม ตอบตามรายการที่ใส่ไว้"""
    answers = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers['Content-Length']))
            body = json.dumps({'choices': [{'message': {'content': answers.pop(0)}}]}).encode()
            self.send_response(200)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass
    server = http.server.HTTPServer(('127.0.0.1', 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv('PCB_MODEL_URL', f'http://127.0.0.1:{server.server_port}/v1')
    yield answers
    server.shutdown()


def test_model_answers_are_used_only_when_valid(model):
    nets = [('N$1', [('U1', '3', 'L7812')])]
    model += ['{"1": "power"}', 'power']
    assert interpret.net_roles(nets) == (['power'], 1)
    assert interpret.net_roles(nets) == (['signal'], 0)
    found = [dict(rule='power_width', net='+12V', layer='top', measured=.25, required=.78, count=1, boxes=[])]
    model += ['1. +12V ด้านบนแคบไป 0.25 mm ควรเป็น 0.78 mm', '1. +12V ด้านบนแคบไป 0.25 mm ควรเป็น 9.99 mm']
    assert interpret.summary_lines(found) == (['+12V ด้านบนแคบไป 0.25 mm ควรเป็น 0.78 mm'], True)
    lines, by_model = interpret.summary_lines(found)
    assert not by_model and '9.99' not in lines[0]


def test_dead_model_falls_back(monkeypatch):
    monkeypatch.setenv('PCB_MODEL_URL', 'http://127.0.0.1:9/v1')
    assert interpret.net_roles([('+5V', [])] * 25) == (['power'] * 25, 0)


def test_open_outline_and_passed_checks_reach_the_page(make_board):
    d = make_board(top=[('line', 5, 5, 15, 5, 1, '+12V')], outline=[(0, 0, 20, 0), (20, 0, 20, 20), (20, 20, 0, 20), (0, 20, 0, .2)])
    b = upload(zipped(d)).json()
    rail = {'name': '+12V', 'groups': [b['copper'][0]['group']], 'amps': 2}
    r = client.post(f'/api/boards/{b["id"]}/check', json={'rails': [rail]}).json()
    (i,) = r['issues']
    assert i['rule'] == 'outline_open' and i['layer'] is None and i['boxes']
    assert any('+12V' in s for s in r['passed'])


# ---- เดากระแส, รับได้กี่ A, ข้อแนะนำการต่อวงจร ----
from pcb_checker.parts import LEVELS  # noqa: E402

U, OX, OY = 0.254, 4000, 3000


def _pad(px, py, net, num):
    return f'PAD~ELLIPSE~{OX + px / U}~{OY - py / U}~8~8~11~{net}~{num}~{.5 / U}~~0~g~0~~Y'


def _lib(ref, value, *pads):
    texts = [f'TEXT~N~0~0~1~0~0~3~~4~{value}~M 0 0~~g', f'TEXT~P~0~0~1~0~0~3~~4~{ref}~M 0 0~~g']
    return '#@$'.join([f'LIB~0~0~package`X`~0~~g~1', *texts, *pads])


PADS = {('J1', '1'): (5, 5, 'VIN'), ('J1', '2'): (5, 10, 'GND'),
        ('U2', '1'): (15, 5, 'VIN'), ('U2', '2'): (15, 10, 'GND'), ('U2', '3'): (15, 15, '+5V')}


@pytest.fixture
def power_supply(make_board):
    """บอร์ดภาคจ่ายไฟเล็ก ๆ: แจ็ก DC -> 7805 เส้น VIN กว้าง 2 mm พร้อมไฟล์ต้นฉบับ EasyEDA"""
    spots = [('pad', x, y, 2, None) for x, y, _ in PADS.values()]
    d = make_board(top=[*spots, ('line', 5, 5, 15, 5, 2, None), ('line', 5, 10, 15, 10, 1, None)], bottom=spots,
                   pth=[(x, y, 1) for x, y, _ in PADS.values()], outline=None)
    shapes = [_lib(ref, value, *[_pad(x, y, net, n) for (r, n), (x, y, net) in PADS.items() if r == ref])
              for ref, value in (('J1', 'DC-005'), ('U2', 'LM7805'))]
    design = json.dumps({'head': {'docType': '3'}, 'shape': shapes}).encode()
    return {'gerber': ('b.zip', zipped(d)), 'design': ('d.json', design)}


def test_upload_returns_guess_capacity_and_advice(power_supply):
    r = client.post('/api/boards', files=power_supply).json()
    assert r['has_design'] and r['guesses']['VIN']['amps'] in LEVELS and r['guesses']['VIN']['source'] == 'table'
    assert r['guesses']['GND']['amps'] == r['guesses']['VIN']['amps'] and r['guesses']['GND']['by'] == []
    assert r['capacity']['VIN']['amps'] == pytest.approx(4.0, abs=.5) and r['capacity']['VIN']['width'] == pytest.approx(2)
    assert {a['rule'] for a in r['advice']} == {'reg_caps'} and all(a['boxes'] for a in r['advice'])


def test_upload_reads_kicad_pcb(power_supply):
    kicad = '(kicad_pcb ' + ' '.join(
        f'(footprint "x" (at {x} {-y}) (property "Reference" "{ref}") (property "Value" "{v}")'
        f' (pad "{n}" thru_hole circle (at 0 0) (size 2 2) (layers "*.Cu") (net 1 "{net}")))'
        for (ref, n), (x, y, net) in PADS.items() for v in [{'J1': 'DC-005', 'U2': 'LM7805'}[ref]]) + ')'
    r = client.post('/api/boards', files={'gerber': power_supply['gerber'], 'design': ('b.kicad_pcb', kicad.encode())}).json()
    assert r['has_design'] and 'VIN' in r['guesses']


def test_gerber_only_has_capacity_but_no_guess(power_supply):
    r = client.post('/api/boards', files={'gerber': power_supply['gerber']}).json()
    assert not r['has_design'] and r['guesses'] == {} and r['advice'] == []
    assert r['advice_skipped'] == ['การต่อวงจร: ไม่ได้แนบไฟล์โปรเจกต์']


def _thin(make_board):
    b = upload(zipped(make_board(top=[('line', 5, 5, 15, 5, .254, 'VIN')]))).json()
    return b['id'], int(next(g for g, n in b['names'].items() if n == 'VIN'))


def _check(key, group, amps, guessed):
    return client.post(f'/api/boards/{key}/check',
                       json={'rails': [{'name': 'VIN', 'groups': [group], 'amps': amps, 'guessed': guessed}]}).json()


def test_guessed_issue_not_sent_to_summary(make_board, monkeypatch):
    calls = []
    monkeypatch.setattr('web.app.summary_lines', lambda found: (calls.append(found), ([], False))[1])
    out = _check(*_thin(make_board), 5, True)
    assert calls == [[]] and out['issues'][0]['text'].startswith('คาดว่า')
    assert out['capacity']['VIN']['width'] == pytest.approx(.254, abs=.01)


def test_user_amps_go_to_summary(make_board, monkeypatch):
    calls = []
    monkeypatch.setattr('web.app.summary_lines', lambda found: (calls.append(found), (['x'] * len(found), False))[1])
    out = _check(*_thin(make_board), 5, False)
    assert calls[0][0]['rule'] == 'power_width' and 'คาดว่า' not in out['issues'][0]['text']


def test_narrow_spot_reaches_the_page_without_summary(make_board, monkeypatch):
    calls = []
    monkeypatch.setattr('web.app.summary_lines', lambda found: (calls.append(found), ([], False))[1])
    d = make_board(top=[('line', 2, 5, 8, 5, 2, 'VIN'), ('line', 8, 5, 12, 5, .4, 'VIN'), ('line', 12, 5, 18, 5, 2, 'VIN')])
    b = upload(zipped(d)).json()
    group = int(next(g for g, n in b['names'].items() if n == 'VIN'))
    out = client.post(f'/api/boards/{b["id"]}/check', json={'rails': [{'name': 'VIN', 'groups': [group]}]}).json()
    assert calls == [[]] and [i['rule'] for i in out['issues']] == ['narrow_spot'] and out['issues'][0]['boxes']


def test_kicad_with_bom_is_not_taken_for_easyeda(power_supply):
    kicad = '﻿(kicad_pcb (footprint "x" (at 5 -5) (property "Reference" "J1") (property "Value" "DC-005")' \
            ' (pad "1" thru_hole circle (at 0 0) (size 2 2) (layers "*.Cu") (net 1 "VIN"))))'
    r = client.post('/api/boards', files={'gerber': power_supply['gerber'], 'design': ('b.kicad_pcb', kicad.encode())})
    assert r.status_code == 200 and r.json()['has_design']


def test_upload_returns_circuits(power_supply):
    r = client.post('/api/boards', files=power_supply).json()
    reg = next(c for c in r['circuits'] if c['ref'] == 'U2')
    assert reg['kind'] == 'power_linear' and reg['by'] == 'table'
    assert '5 V' in reg['calc']['text'] and reg['calc']['ok'] is True
    assert reg['boxes']
    assert r['board_line'].startswith('บอร์ดนี้มี: ')


def test_upload_without_design_has_no_circuits(power_supply):
    r = client.post('/api/boards', files={'gerber': power_supply['gerber']}).json()
    assert r['circuits'] == [] and r['board_line'] == ''


def test_upload_placement_counts(power_supply):
    r = client.post('/api/boards', files=power_supply).json()
    assert isinstance(r['placement_ok'], int)


def test_circuit_check_failure_does_not_break_upload(power_supply, monkeypatch):
    def boom(*a, **k):
        raise ZeroDivisionError
    monkeypatch.setattr('web.app.find_circuits', boom)
    r = client.post('/api/boards', files=power_supply)
    assert r.status_code == 200
    j = r.json()
    assert j['circuits'] == [] and j['guesses'] and any('วงจร' in s for s in j['advice_skipped'])


def test_results_page_has_tabs_summary_and_check_bar():
    page = client.get('/app.html').text
    for part in ('id="summary"', 'id="tab-result"', 'id="tab-circuits"', 'id="tab-rails"', 'role="tablist"', 'id="check-bar"'):
        assert part in page
    assert page.index('id="check-bar"') < page.index('id="check"')


def _vin_rails(board, amps=6):
    return {'rails': [{'name': 'VIN', 'groups': [int(g) for g, n in board['names'].items() if n == 'VIN'], 'amps': amps}]}


def test_widen_returns_new_board_and_download(power_supply):
    b = client.post('/api/boards', files=power_supply).json()
    r = client.post(f'/api/boards/{b["id"]}/widen', json=_vin_rails(b))
    assert r.status_code == 200, r.text
    r = r.json()
    assert r['ok'] and r['problems'] == [] and r['download']
    assert r['changed'] and r['changed'][0]['net'] == 'VIN' and r['changed'][0]['new'] > 3.5
    assert r['drawing']['copper'] and 'power_width' not in [i['rule'] for i in r['check']['issues']]


def test_widen_without_design_is_refused(power_supply):
    b = client.post('/api/boards', files={'gerber': power_supply['gerber']}).json()
    rails = {'rails': [{'name': 'VIN', 'groups': [b['copper'][0]['group']], 'amps': 6}]}
    r = client.post(f'/api/boards/{b["id"]}/widen', json=rails)
    assert r.status_code == 400 and 'ไฟล์โปรเจกต์' in r.json()['detail']


def test_failed_verify_gives_no_download(power_supply, monkeypatch):
    monkeypatch.setattr(jobs, 'verify_widened', lambda *a: ['เส้น VIN กับ GND แตะกันแล้ว'])
    monkeypatch.setattr(jobs, 'run', lambda job, *args, **kw: job(*args))  # ให้ monkeypatch มีผลใน process เดียวกัน
    b = client.post('/api/boards', files=power_supply).json()
    r = client.post(f'/api/boards/{b["id"]}/widen', json=_vin_rails(b)).json()
    assert not r['ok'] and r['download'] is None and r['problems'] == ['เส้น VIN กับ GND แตะกันแล้ว']


def test_download_has_warning_file(power_supply):
    b = client.post('/api/boards', files=power_supply).json()
    key = client.post(f'/api/boards/{b["id"]}/widen', json=_vin_rails(b)).json()['download']
    r = client.get(f'/api/fixes/{key}')
    assert r.status_code == 200 and 'b-widened.zip' in r.headers['content-disposition']
    z = zipfile.ZipFile(io.BytesIO(r.content))
    assert 'ไม่ตรงกับโปรเจกต์ EasyEDA ของคุณแล้ว' in z.read('อ่านก่อน.txt').decode('utf-8')
    assert client.get('/api/fixes/nope').status_code == 404


def test_results_page_has_widen_button():
    page = client.get('/app.html').text
    for part in ('id="widen"', 'id="widen-result"', 'id="widen-download"', 'data-version="after"'):
        assert part in page


def test_download_key_is_not_a_board(power_supply):
    b = client.post('/api/boards', files=power_supply).json()
    key = client.post(f'/api/boards/{b["id"]}/widen', json=_vin_rails(b)).json()['download']
    assert client.post(f'/api/boards/{key}/check', json=_vin_rails(b)).status_code == 404
    assert client.post(f'/api/boards/{key}/widen', json=_vin_rails(b)).status_code == 404


# ---- ปุ่ม B: จัดเส้นใหม่ทั้งบอร์ด ----
from pcb_checker import reroute as rr  # noqa: E402


def _track(layer, w, net, *pts):
    return f'TRACK~{w / U}~{layer}~{net}~' + ' '.join(f'{OX + x / U} {OY - y / U}' for x, y in pts) + '~g~0'


@pytest.fixture
def routable(power_supply, tmp_path, monkeypatch):
    """power_supply ที่ไฟล์โปรเจกต์มีลายเดิมตรงกับ Gerber และเครื่องมี Freerouting"""
    design = json.loads(power_supply['design'][1])
    design['shape'] += [_track('1', 2, 'VIN', (5, 5), (15, 5)), _track('1', 1, 'GND', (5, 10), (15, 10))]
    exe = tmp_path / 'freerouting.exe'
    exe.write_bytes(b'')
    monkeypatch.setenv('PCB_FREEROUTING', str(exe))
    monkeypatch.setattr(jobs, 'run', lambda job, *args, **kw: job(*args))  # ให้ monkeypatch มีผลใน process เดียวกัน
    return {**power_supply, 'design': ('d.json', json.dumps(design).encode())}


def _ses(*wires):
    """wires: (กว้าง, [(x, y)] mm ของบอร์ดทดสอบ, ชื่อแทน) ชื่อแทนเรียงตามชื่อเส้น: N1 = +5V, N2 = GND, N3 = VIN"""
    c = lambda x, y: f'{(x + OX * U) * 10000:.0f} {(y - OY * U) * 10000:.0f}'
    body = '\n'.join(f'(net {n} (wire (path B.Cu {w * 10000:.0f} ' + ' '.join(c(*p) for p in pts) + ')))'
                     for w, pts, n in wires)
    return f'(session b (routes (resolution um 10) (network_out\n{body})))'


ROUTED = [(2.1, [(5, 5), (15, 5)], 'N3'), (1.0, [(5, 10), (15, 10)], 'N2')]


def test_upload_reports_reroute_options(routable):
    r = client.post('/api/boards', files=routable).json()
    assert r['reroute'] == {'layers': ['bottom', 'top'], 'default': 'top', 'blocked': {}, 'reason': None}


def test_reroute_hidden_without_freerouting(routable, monkeypatch):
    monkeypatch.delenv('PCB_FREEROUTING')
    assert client.post('/api/boards', files=routable).json()['reroute'] is None
    assert client.post('/api/boards', files={'gerber': routable['gerber']}).json()['reroute'] is None


def test_reroute_returns_new_board_and_download(routable, monkeypatch):
    monkeypatch.setattr(rr, 'run_freerouting', lambda *a, **k: _ses(*ROUTED))
    b = client.post('/api/boards', files=routable).json()
    r = client.post(f'/api/boards/{b["id"]}/reroute', json={**_vin_rails(b), 'layer': 'bottom'})
    assert r.status_code == 200, r.text
    r = r.json()
    assert r["problems"] == [] and r["ok"] and r["unrouted"] == [] and r["download"] and r["id"], r
    assert r['drawing']['copper'] and r['check'] is not None
    got = client.get(f'/api/fixes/{r["download"]}')
    assert 'rerouted' in got.headers['content-disposition']
    note = zipfile.ZipFile(io.BytesIO(got.content)).read('อ่านก่อน.txt').decode()
    assert 'จัดเส้นใหม่' in note


def test_reroute_unrouted_gives_no_download(routable, monkeypatch):
    monkeypatch.setattr(rr, 'run_freerouting', lambda *a, **k: _ses(ROUTED[0]))
    b = client.post('/api/boards', files=routable).json()
    r = client.post(f'/api/boards/{b["id"]}/reroute', json={**_vin_rails(b), 'layer': 'bottom'}).json()
    assert not r['ok'] and r['download'] is None and r['unrouted'] == ['GND'] and r['problems']


def test_reroute_blocked_layer_is_refused(routable):
    design = json.loads(routable['design'][1])
    design['shape'].append(_lib('U3', 'AMS1117', _pad(10, 15, '+5V', '1').replace('~8~8~11~', '~4~4~1~')))
    b = client.post('/api/boards', files={**routable, 'design': ('d.json', json.dumps(design).encode())}).json()
    assert 'bottom' in b['reroute']['blocked']
    r = client.post(f'/api/boards/{b["id"]}/reroute', json={**_vin_rails(b), 'layer': 'bottom'})
    assert r.status_code == 400 and 'U3' in r.json()['detail']


def test_reroute_waits_for_the_one_running(routable, monkeypatch):
    monkeypatch.setattr(web, 'ROUTE_WAIT', .1)
    b = client.post('/api/boards', files=routable).json()
    with rr.ROUTE_LOCK:
        r = client.post(f'/api/boards/{b["id"]}/reroute', json={**_vin_rails(b), 'layer': 'bottom'})
    assert r.status_code == 503 and 'จัดเส้น' in r.json()['detail']


def test_results_page_has_reroute_button():
    page = client.get('/app.html').text
    for part in ('id="reroute"', 'id="reroute-layer"', 'id="reroute-why"', 'id="reroute-tools"'):
        assert part in page


def test_home_is_landing_page_with_two_buttons():
    page = client.get('/').text
    assert 'id="board"' in page and 'hero.js' in page and 'logo.png' in page
    assert 'href="app.html?page=design"' in page and 'href="app.html?page=check"' in page
    for path in ('/hero.js', '/hero.css', '/board.json', '/logo.png', '/vendor/three.module.js', '/vendor/three.core.js'):
        assert client.get(path).status_code == 200, path


def test_app_page_moved_and_links_home():
    page = client.get('/app.html').text
    assert 'id="maker"' in page and 'id="start"' in page and 'href="./"' in page


def test_app_page_switches_between_design_and_check():
    page = client.get('/app.html').text
    assert 'href="app.html?page=design"' in page and 'href="app.html?page=check"' in page
    js = client.get('/app.js').text
    assert "get('page')" in js and 'dataset.page' in js
    css = client.get('/style.css').text
    assert '[data-page="design"] #upload' in css and '[data-page="check"] #maker' in css
