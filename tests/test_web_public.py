"""เปิดเว็บให้คนนอกใช้: จำกัดจำนวนครั้ง ต่อคิวมีเพดาน ไม่รับคำขอที่ไม่บอกขนาด ไม่เก็บ IP"""
import threading

import pytest
from fastapi.testclient import TestClient

from pcb_checker import interpret
from web import app as web
from web import limits
from web.__main__ import server_options


@pytest.fixture
def client(monkeypatch):
    monkeypatch.delenv('PCB_MODEL_URL', raising=False)
    monkeypatch.setattr(interpret, 'ask', lambda m, timeout=60: None)
    return TestClient(web.app)


def ask(client, text='ไฟกะพริบ 1 Hz ใช้ถ่าน 9V'):
    return client.post('/api/design/parse', json={'text': text})


def test_too_many_requests_is_429_in_thai_and_page_still_opens(client):
    most = web.RATES['parse'].most
    assert all(ask(client).status_code == 200 for _ in range(most))
    r = ask(client)
    assert r.status_code == 429 and 'รอ' in r.json()['detail'] and int(r.headers['retry-after']) >= 1
    assert r.headers['x-content-type-options'] == 'nosniff'
    assert client.get('/app.html').status_code == 200
    assert client.post('/api/design/build', json={'spec': {'circuit': 'led'}}).status_code == 200   # คนละโควตา


def test_rate_counts_each_visitor_and_frees_up_after_a_minute():
    now = [0.0]
    rate = limits.Rate(2, clock=lambda: now[0])
    assert [rate.wait('a'), rate.wait('a')] == [0, 0]
    assert rate.wait('a') == 60 and rate.wait('b') == 0
    now[0] = 60.5
    assert rate.wait('a') == 0


def test_rate_forgets_visitors():
    now = [0.0]
    rate = limits.Rate(2, clock=lambda: now[0])
    rate.wait('a')
    now[0] = 61
    rate.forget_old()
    assert not rate.hits


def test_ipv6_visitor_is_one_network():
    assert limits.visitor('2001:db8:1:2::1') == limits.visitor('2001:db8:1:2:ffff::9')
    assert limits.visitor('10.0.0.1') != limits.visitor('10.0.0.2')
    assert limits.visitor('::ffff:10.0.0.1') == limits.visitor('10.0.0.1')
    assert limits.visitor('testclient') == 'testclient'


@pytest.mark.parametrize('path,kind', [
    ('/api/design/parse', 'parse'), ('/api/design/build', 'build'), ('/api/boards', 'board'),
    ('/api/boards/x/check', 'board'), ('/api/boards/x/widen', 'board'), ('/api/boards/x/reroute', 'reroute')])
def test_every_post_has_a_rate(path, kind):
    assert web.rate_for(path) is web.RATES[kind]


def test_gate_refuses_at_once_when_the_queue_is_full():
    gate = limits.Gate(threading.BoundedSemaphore(1), waiting=1)
    assert gate.acquire(timeout=1)
    got = []
    t = threading.Thread(target=lambda: got.append(gate.acquire(timeout=10)))
    t.start()
    while not gate.queued:
        pass
    assert gate.acquire(timeout=10) is False   # คิวเต็ม ไม่รอ
    gate.release()
    t.join(5)
    assert got == [True] and gate.queued == 0


def test_busy_model_is_503(client, monkeypatch):
    full = limits.Gate(threading.BoundedSemaphore(1), waiting=0)
    assert full.acquire(timeout=1)
    monkeypatch.setattr(web, 'MODEL', full)
    assert ask(client).status_code == 503


def test_model_slot_is_given_back(client, monkeypatch):
    monkeypatch.setattr(web, 'MODEL', limits.Gate(threading.BoundedSemaphore(1), waiting=0))
    assert [ask(client, t).status_code for t in ('ทำวงจรวิทยุ FM', 'ไฟกะพริบ 1 Hz')] == [422, 200]


def test_body_without_length_is_refused(client):
    r = client.post('/api/design/parse', content=iter([b'{"text": "led"}']), headers={'content-type': 'application/json'})
    assert r.status_code == 411


def test_json_body_is_limited_below_upload_size(client):
    r = client.post('/api/design/build', content=b' ' * (web.MAX_JSON + 1), headers={'content-type': 'application/json'})
    assert r.status_code == 413


def test_visitor_addresses_are_not_logged():
    assert server_options('127.0.0.1', 8000)['access_log'] is False


def test_pages_tell_visitors_about_data_and_mistakes(client):
    page = client.get('/app.html').text
    assert 'AI อาจ' in page and 'ไม่บันทึกประโยค' in page
