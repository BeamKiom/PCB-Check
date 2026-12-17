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
