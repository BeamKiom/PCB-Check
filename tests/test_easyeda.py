import json

import pytest

from pcb_checker.__main__ import main
from pcb_checker.easyeda import DesignReadError, apply_design, read_design
from pcb_checker.reader import read_board

U = 0.254  # หน่วยของ EasyEDA = 10 mil
OX, OY = 4000, 3000


def x(mm):
    return OX + mm / U


def y(mm):
    return OY - mm / U


def pad(px, py, net, num, layer=11, hole=.5):
    return f'PAD~ELLIPSE~{x(px)}~{y(py)}~8~8~{layer}~{net}~{num}~{hole / U}~~0~gge1~0~~Y'


def lib(ref, value, *pads):
    texts = [f'TEXT~N~0~0~1~0~0~3~~4~{value}~M 0 0~~g', f'TEXT~P~0~0~1~0~0~3~~4~{ref}~M 0 0~~g']
    return '#@$'.join([f'LIB~0~0~package`TO-220`BOM_Manufacturer Part`{value}X`~0~~gge9~1', *texts, *pads])


SHAPES = [
    lib('U1', 'L7812', pad(5, 5, 'VIN', 1), pad(8, 5, 'GND', 2), pad(13, 5, '+12V', 3)),
    lib('J1', 'CONN', pad(5, 15, 'VIN', 1), pad(9, 15, 'GND', 2)),
    f'VIA~{x(16)}~{y(9)}~2.4~+12V~0.6~gge3~0',
    f'TRACK~1~2~SIG~{x(10)} {y(18)} {x(14)} {y(18)}~gge4~0',
]
PADS = [('pad', *p, 2, None) for p in [(5, 5), (8, 5), (13, 5), (5, 15), (9, 15), (16, 9)]]


@pytest.fixture
def files(make_board, tmp_path):
    def make(shapes=SHAPES, doc='3', shift=0):
        # Gerber เลื่อนไปจากไฟล์ต้นฉบับ เหมือนตอนตั้งจุด origin คนละที่
        s = [(p[0], p[1] + shift, p[2] + shift, *p[3:]) for p in PADS]
        holes = [(p[1], p[2], .6 if p[1] == 16 + shift else 1) for p in s]
        trace = ('line', 13 + shift, 5 + shift, 16 + shift, 9 + shift, .254, None)
        sig = ('line', 10 + shift, 18 + shift, 14 + shift, 18 + shift, .3, None)
        d = make_board(top=[*s, trace], bottom=[*s, sig], pth=holes, outline=None)
        j = tmp_path / 'design.json'
        j.write_text(json.dumps({'head': {'docType': doc}, 'shape': shapes}), encoding='utf-8')
        return d, j
    return make


def test_reads_parts_and_pins(files):
    d = read_design(files()[1])
    assert [(p.ref, p.value, p.number) for p in d.pins['VIN']] == [('J1', 'CONNX', '1'), ('U1', 'L7812X', '1')]
    assert set(d.pins) == {'VIN', 'GND', '+12V'}


@pytest.mark.parametrize('shift', [0, 3.3])
def test_names_copper_even_when_origin_differs(files, shift):
    folder, j = files(shift=shift)
    b = read_board(folder)
    apply_design(b, read_design(j))
    assert b.net_names == ['+12V', 'GND', 'SIG', 'VIN']
    trace = next(p for p in b.pieces if p.kind == 'trace' and p.layer == 'top')
    assert b.net_of(trace) == '+12V'
    assert b.net_pins['+12V'][0].ref == 'U1'


def test_design_of_another_board_is_refused(files):
    other = [lib('U1', 'X', *[pad(i * i * 1.37, i * 2.9, 'A', i) for i in range(1, 9)])]
    folder, j = files(shapes=other)
    with pytest.raises(DesignReadError, match='คนละบอร์ด'):
        apply_design(read_board(folder), read_design(j))


def test_schematic_and_broken_json_are_refused(files, tmp_path):
    with pytest.raises(DesignReadError, match='PCB'):
        read_design(files(doc='1')[1])
    bad = tmp_path / 'bad.json'
    bad.write_text('{')
    with pytest.raises(DesignReadError):
        read_design(bad)
    with pytest.raises(DesignReadError, match='ไม่พบไฟล์'):
        read_design(tmp_path / 'none.json')


def test_cli_with_design(files, tmp_path, capsys):
    folder, j = files()
    args = [str(folder), '--design', str(j), '-o', str(tmp_path / 'r.png')]
    assert main([*args, '--current', '+12V=2']) == 1
    assert '+12V' in capsys.readouterr().out
    main([*args, '--nets'])
    out = capsys.readouterr().out
    assert 'VIN: J1.1 (CONNX), U1.1 (L7812X)' in out


def test_pin_has_position(files):
    d = read_design(files()[1])
    u1 = next(p for p in d.pins['+12V'] if p.ref == 'U1')
    assert u1.at == pytest.approx((x(13) * U, -y(5) * U))


def test_apply_design_shifts_pin_positions(files):
    folder, j = files(shift=3.3)
    design = read_design(j)
    before = next(p for p in design.pins['+12V'] if p.ref == 'U1').at
    b = read_board(folder)
    apply_design(b, design)
    after = b.net_pins['+12V'][0].at
    # Gerber อยู่ที่ (13, 5) + 3.3 ส่วนไฟล์ต้นฉบับอยู่ที่ (13, 5) ในหน่วยของมันเอง
    assert after == pytest.approx((13 + 3.3, 5 + 3.3), abs=1e-3)
    assert before != pytest.approx(after)


def test_pin_equality_ignores_position():
    from pcb_checker.easyeda import Pin
    assert Pin('U1', '1', 'X') == Pin('U1', '1', 'X', at=(1, 2))
