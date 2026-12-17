import io
import re
import zipfile

import pytest

from design_cases import CASES, made
from pcb_checker.design.kicad_out import project_zip, write_sch
from pcb_checker.design.sexpr import find, find_all, parse


def placed(tree):
    return [s for s in find_all(tree, 'symbol') if find(s, 'lib_id')]


@pytest.mark.parametrize('circuit,extra', CASES)
def test_schematic_is_well_formed(circuit, extra):
    t = made(circuit, extra)
    text = write_sch(t, 'ทดสอบ')
    tree = parse(text)
    assert tree[0] == 'kicad_sch' and find(tree, 'version')[1] == '20250114'
    libs = {s[1] for s in find_all(find(tree, 'lib_symbols'), 'symbol')}
    assert {p.lib_id for p in t.parts} <= libs
    for s in placed(tree):
        props = {p[1]: p[2] for p in find_all(s, 'property')}
        assert 'Footprint' in props and props['Reference'] and find(s, 'instances')
        if not props['Reference'].startswith('#'):
            assert props['Footprint']
    uuids = re.findall(r'\(uuid "([^"]+)"\)', text)
    assert len(uuids) == len(set(uuids))
    assert len(find_all(tree, 'wire')) >= len(t.wires)


def test_wires_are_written_split_at_every_connection():
    from pcb_checker.design.templates import segments
    t = made('555_astable')
    tree = parse(write_sch(t, 'x'))
    assert len(find_all(tree, 'wire')) == len(segments(t)) and find_all(tree, 'junction')


def test_zip_opens_as_project():
    data = project_zip(made('led'), 'led', 'ไฟ LED')
    names = zipfile.ZipFile(io.BytesIO(data)).namelist()
    assert sorted(names) == ['led.kicad_pro', 'led.kicad_sch', 'led.kicad_sym'] and all(n.isascii() for n in names)


@pytest.mark.parametrize('circuit,extra', CASES)
def test_schematic_text_is_ascii_for_kicad_fonts(circuit, extra):
    """ฟอนต์ของ KiCad ไม่มีภาษาไทย (ขึ้นเป็นกล่อง □) จึงต้องเป็นอักษรอังกฤษทั้งไฟล์"""
    assert write_sch(made(circuit, extra), 'Test').replace('µ', '').isascii()   # µ มีในฟอนต์ KiCad


def test_fields_of_turned_parts_read_horizontally():
    """KiCad หมุนข้อความตามอุปกรณ์: ตัวที่หมุน 90° ต้องเก็บมุมข้อความ 90 จึงจะแสดงแนวนอน และไม่ตั้งชิดซ้ายขวา"""
    tree = parse(write_sch(made('555_astable'), 'x'))
    for s in placed(tree):
        rot = int(float(find(s, 'at')[3]))
        for p in find_all(s, 'property')[:2]:
            assert int(float(find(p, 'at')[3])) == (90 if rot in (90, 270) else 0)
            if rot or find(s, 'mirror'):
                assert not find(find(p, 'effects'), 'justify')
