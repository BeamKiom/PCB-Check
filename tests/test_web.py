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
