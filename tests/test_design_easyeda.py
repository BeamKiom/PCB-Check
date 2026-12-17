import json
import re
from collections import defaultdict

import pytest

from design_cases import CASES, made
from pcb_checker.design.easyeda_out import write_easyeda
from pcb_checker.design.templates import segments


def sheet(t):
    doc = json.loads(write_easyeda(t, 'Test'))
    assert doc['docType'] == '5' and doc['editorVersion'].startswith('6.')
    data = doc['schematics'][0]['dataStr']
    assert data['head']['docType'] == '1'
    return data['shape']


def nets_from_easyeda(shapes):
    """ต่อเส้นกลับจากรูปใน EasyEDA: ปลายสาย ขาอุปกรณ์ ป้ายชื่อเส้น และสัญลักษณ์ไฟชื่อเดียวกัน"""
    parent = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            x = parent[x]
        return x

    def join(a, b):
        parent[find(a)] = find(b)

    pt = lambda x, y: ('pt', round(float(x), 2), round(float(y), 2))
    pins = []
    for s in shapes:
        kind = s.split('~')[0]
        if kind == 'W':
            xy = s.split('~')[1].split()
            for i in range(0, len(xy) - 2, 2):
                join(pt(*xy[i:i + 2]), pt(*xy[i + 2:i + 4]))
        elif kind == 'N':
            f = s.split('~')
            join(pt(f[1], f[2]), ('name', f[5]))
        elif kind == 'F':
            head, at, text = s.split('^^')[:3]
            join(pt(*at.split('~')), ('name', text.split('~')[0]))
        elif kind == 'LIB':
            ref = re.search(r'#@\$T~P~[^@]*?~comment~([^~]+)~', s).group(1)
            for p in s.split('#@$'):
                if p.startswith('P~'):
                    f = p.split('^^')[0].split('~')
                    pins.append((ref, f[3]))
                    join(('pin', ref, f[3]), pt(f[4], f[5]))
    groups = defaultdict(set)
    for ref, n in pins:
        groups[find(('pin', ref, n))].add((ref, n))
    return sorted(sorted(g) for g in groups.values())


@pytest.mark.parametrize('circuit,extra', CASES)
def test_easyeda_sheet_connects_like_the_circuit(circuit, extra):
    t = made(circuit, extra)
    assert nets_from_easyeda(sheet(t)) == sorted(sorted(set(v)) for v in t.nets.values())


@pytest.mark.parametrize('circuit,extra', CASES)
def test_easyeda_has_every_part_wire_and_power_flag(circuit, extra):
    t = made(circuit, extra)
    shapes = sheet(t)
    kinds = defaultdict(int)
    for s in shapes:
        kinds[s.split('~')[0]] += 1
    real = [p for p in t.parts if not p.ref.startswith('#')]
    assert kinds['LIB'] == len(real) and kinds['W'] == len(segments(t))
    assert kinds['F'] == len(t.parts) - len(real)
    text = '\n'.join(shapes)
    for p in real:
        assert f'comment~{p.ref}~' in text and f'comment~{p.value}~' in text
        assert f'package`{p.footprint.split(":")[-1]}`' in text


def test_ids_are_unique():
    ids = re.findall(r'~(gge\w+)~', '\n'.join(sheet(made('555_pwm'))))
    assert len(ids) == len(set(ids))
