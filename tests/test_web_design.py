import io
import json
import zipfile

import pytest
from fastapi.testclient import TestClient

from pcb_checker import interpret
from web import app as web


@pytest.fixture
def client(monkeypatch):
    monkeypatch.delenv('PCB_MODEL_URL', raising=False)
    monkeypatch.setattr(interpret, 'ask', lambda m, timeout=60: None)
    return TestClient(web.app)


def test_parse_then_build_then_download(client):
    r = client.post('/api/design/parse', json={'text': 'ไฟกะพริบ 2 ครั้งต่อวินาที ใช้ถ่าน 9V'}).json()
    assert r['by'] == 'rules' and r['spec']['circuit'] == '555_astable' and 'duty' in r['guessed']
    b = client.post('/api/design/build', json={'spec': r['spec']}).json()
    assert b['ok'] and b['svg'].startswith('<svg') and b['steps'] and ['R1', '1k'] in b['parts']
    z = client.get(f"/api/design/{b['key']}/download")
    assert z.status_code == 200 and z.headers['content-type'] == 'application/zip'
    assert sorted(zipfile.ZipFile(io.BytesIO(z.content)).namelist()) == \
        ['555_astable.kicad_pro', '555_astable.kicad_sch', '555_astable.kicad_sym']
    e = client.get(f"/api/design/{b['key']}/download?format=easyeda")
    assert e.status_code == 200 and json.loads(e.content)['schematics']
    assert '555_astable-easyeda.json' in e.headers['content-disposition']


def test_unknown_and_bad_spec_are_422_in_thai(client):
    assert client.post('/api/design/parse', json={'text': 'ทำวงจรวิทยุ FM'}).status_code == 422
    r = client.post('/api/design/build', json={'spec': {'circuit': 'lm317', 'vout_v': 20, 'vin_v': 12}})
    assert r.status_code == 422 and 'V' in r.json()['detail']


def test_unknown_key_is_404(client):
    assert client.get('/api/design/nope/download').status_code == 404


def test_text_length_is_limited(client):
    assert client.post('/api/design/parse', json={'text': ''}).status_code == 422
    assert client.post('/api/design/parse', json={'text': 'ก' * 301}).status_code == 422


def test_failed_recheck_blocks_download(client, monkeypatch):
    from pcb_checker import design
    real = design.verify
    monkeypatch.setattr(design, 'verify', lambda *a: design.Verified(False, 'ไม่ตรง', []))
    b = client.post('/api/design/build', json={'spec': {'circuit': 'led'}}).json()
    monkeypatch.setattr(design, 'verify', real)
    assert not b['ok'] and client.get(f"/api/design/{b['key']}/download").status_code == 409


def test_page_svg_has_no_inline_style_for_csp(client):
    b = client.post('/api/design/build', json={'spec': {'circuit': 'led'}}).json()
    assert '<style' not in b['svg'] and ' style=' not in b['svg']


def build(client, **body):
    r = client.post('/api/design/build', json=body)
    assert r.status_code == 200, r.text
    return r.json()


def test_each_request_is_a_random_look(client):
    last, seen = None, set()
    for _ in range(80):   # LED มี 9 หน้าตา
        b = build(client, spec={'circuit': 'led'}, shuffle=True, last=last)
        assert b['ok'] and [b['variant'], b['layout']] != last
        last = [b['variant'], b['layout']]
        seen.add(tuple(last))
    assert len(seen) >= 7


def test_look_can_be_kept(client):
    b = build(client, spec={'circuit': 'lm317', 'vout_v': 5}, variant='78xx', layout=2)
    assert (b['variant'], b['layout']) == ('78xx', 2) and ['U1', 'LM7805'] in b['parts']


def test_variant_that_no_longer_fits_falls_back(client):
    b = build(client, spec={'circuit': 'lm317', 'vout_v': 5.5}, variant='78xx', layout=1)
    assert b['variant'] == 'std' and b['switched'] and b['layout'] == 1
    assert not build(client, spec={'circuit': 'led'}, variant='triple')['switched']


def test_sentence_steers_the_variant(client):
    assert build(client, spec={'circuit': 'lm317', 'vout_v': 5}, shuffle=True, text='จ่าย 5V จากหม้อแปลง')['variant'] == 'ac78xx'


def test_bad_look_is_422(client):
    for extra in ({'variant': 'nope'}, {'layout': 3}, {'last': ['std', 9]}):
        assert client.post('/api/design/build', json={'spec': {'circuit': 'led'}, **extra}).status_code == 422
    assert client.post('/api/design/build', json={'spec': {'circuit': ['x']}, 'shuffle': True}).status_code == 422
