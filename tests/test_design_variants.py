"""17 แบบ × 3 ผัง: วงจรต้องต่อเหมือนที่ประกาศ ตัวคำนวณเดิมตรวจผ่าน และของบนแผ่นไม่ทับกัน"""
import itertools
import random

import pytest

from pcb_checker import design
from pcb_checker.design.easyeda_out import write_easyeda
from pcb_checker.design.kicad_out import write_sch
from pcb_checker.design.layout import LAYOUTS, body_box, boxes, label_box, overlap, text_boxes
from pcb_checker.design.templates import dangling, drawn_nets, segments
from pcb_checker.design.variants import VARIANTS, choose, options
from test_design_easyeda import nets_from_easyeda, sheet

BASE = {'555_astable': [{'freq_hz': 1}, {'freq_hz': 1000, 'supply_v': 12}], '555_monostable': [{'time_s': 10}, {'time_s': .05}],
        '555_pwm': [{}], 'lm317': [{'vout_v': 5}, {'vout_v': 12}, {'vout_min_v': 1.25, 'vout_max_v': 12}, {'vout_min_v': 5, 'vout_max_v': 12}],
        'opamp_noninv': [{'gain': 11}, {'gain_min': 2, 'gain_max': 20}, {'gain_min': 1, 'gain_max': 11}, {'gain': 1}], 'led': [{}, {'supply_v': 12}]}
CASES = [(c, e, v, n) for c, specs in BASE.items() for e in specs
         for v in options({'circuit': c, **e}) for n in range(LAYOUTS)]


def made(c, e, v, n):
    d = design.build({'circuit': c, **e}, v, n)
    assert not isinstance(d, str), d
    return d


def crossed(t):
    """สายที่พาดผ่านข้อความหรือกลางตัวอุปกรณ์"""
    texts = [(p.ref, b) for p in t.parts for b in text_boxes(p)] + [(lb.text, label_box(lb)) for lb in t.labels]
    bodies = [(p.ref, body_box(p)) for p in t.parts if not p.ref.startswith('#')]
    out = []
    for a, b, _ in segments(t):
        wire = min(a[0], b[0]) - .05, min(a[1], b[1]) - .05, max(a[0], b[0]) + .05, max(a[1], b[1]) + .05
        hit = lambda box, m: min(wire[2], box[2] - m) > max(wire[0], box[0] + m) and min(wire[3], box[3] - m) > max(wire[1], box[1] + m)
        out += [(a, b, ref) for ref, box in texts if hit(box, .3)] + [(a, b, ref) for ref, box in bodies if hit(box, .9)]   # ลูกศรของ LED เลยปลายขาไป .76
    return out


def test_seventeen_variants_all_covered():
    assert sum(len(v) for v in VARIANTS.values()) == 17
    assert {(c, v) for c, _, v, _ in CASES} == {(c, v) for c, vs in VARIANTS.items() for v in vs}


@pytest.mark.parametrize('c,e,v,n', CASES)
def test_variant_is_right_in_every_layout(c, e, v, n):
    d = made(c, e, v, n)
    t = d.template
    declared = sorted(sorted(set(p)) for p in t.nets.values())
    assert sorted(sorted(p) for p in drawn_nets(t)) == declared
    assert nets_from_easyeda(sheet(t)) == declared
    assert not dangling(t)
    assert d.verified.ok, (d.verified.text, d.verified.advice)
    assert all(p.footprint for p in t.parts if not p.ref.startswith('#'))
    assert not [p.ref for p in t.parts if p.mirror and p.rot], 'KiCad: ไม่ใช้กลับด้านพร้อมหมุน'
    assert write_sch(t, 'Test').replace('µ', '').isascii() and write_easyeda(t, 'Test')
    # ออปแอมป์ (สามเหลี่ยม) กับบริดจ์ (ข้าวหลามตัด) มีมุมกรอบว่าง ข้อความของตัวเองวางตรงมุมนั้นได้
    lib = {(p.ref, p.unit): p.lib_id for p in t.parts}
    corner = lambda a, b: a[0][0] != 'label' and a[0][:2] == b[0][:2] and lib[a[0][:2]].startswith(('Amplifier', 'Diode_Bridge'))
    assert not [(a[0], b[0]) for a, b in itertools.combinations(boxes(t), 2) if overlap(a[1], b[1]) and not corner(a, b)]
    assert not crossed(t)


@pytest.mark.parametrize('c', VARIANTS)
def test_every_look_is_a_different_picture(c):
    spec = {'circuit': c, **BASE[c][0]}
    looks = [(v, n) for v in options(spec) for n in range(LAYOUTS)]
    assert len({design.build(spec, *look).svg for look in looks}) == len(looks)
    assert {choose(c, options(spec), rng=random.Random(k)) for k in range(300)} == set(looks)


def test_layouts_keep_the_same_circuit():
    for c, vs in VARIANTS.items():
        for v in options({'circuit': c, **BASE[c][0]}):
            nets = [made(c, BASE[c][0], v, n).template.nets for n in range(LAYOUTS)]
            assert nets[0] == nets[1] == nets[2]


def test_adjustable_range_covers_request_and_keeps_1k():
    from pcb_checker.values import parse_value
    a = made('555_astable', {'freq_hz': 1}, 'speed', 0).picked
    assert a.actual['freq_min_hz'] < 1 < a.actual['freq_max_hz'] and parse_value(a.values['R2'], 'ohm') >= 1000
    m = made('555_monostable', {'time_s': 10}, 'button_adj', 0).picked
    assert m.actual['time_min_s'] < 10 < m.actual['time_max_s'] and parse_value(m.values['R1'], 'ohm') >= 1000


def test_variants_that_do_not_fit_are_not_offered():
    assert '78xx' in options({'circuit': 'lm317', 'vout_v': 5}) and 'ac78xx' in options({'circuit': 'lm317', 'vout_v': 5})
    assert not {'78xx', 'ac78xx'} & set(options({'circuit': 'lm317', 'vout_v': 5.5}))
    assert 'ac78xx' not in options({'circuit': 'lm317', 'vout_v': 5, 'vin_v': 12})   # บอกไฟเข้า DC มาแล้ว
    assert 'buffer' not in options({'circuit': 'opamp_noninv', 'gain': 1})
    assert isinstance(design.build({'circuit': 'lm317', 'vout_v': 5.5}, '78xx'), str)
    assert isinstance(design.build({'circuit': 'led'}, 'nope'), str)


def test_transformer_has_enough_voltage():
    for vout in (5, 12, 15):
        d = made('lm317', {'vout_v': vout}, 'ac78xx', 0)
        a = d.picked.actual
        assert a['vdc_min_v'] >= vout + 2.5 and a['vdc_max_v'] <= 35
        assert d.spec['vin_v'] is None and 'หม้อแปลง' in d.picked.text


def test_words_in_sentence_steer_the_choice():
    got = lambda c, spec, text: {choose(c, options({'circuit': c, **spec}), text, rng=random.Random(k))[0] for k in range(60)}
    assert got('lm317', {'vout_v': 5}, 'ใช้ LM317 จ่าย 5V') == {'std', 'protect'}
    assert got('lm317', {'vout_v': 5}, 'จ่าย 5V จากหม้อแปลง') == {'ac78xx'}
    assert got('555_monostable', {'time_s': 5}, 'กดปุ่มแล้วติด 5 วินาที') == {'button', 'button_adj'}
    assert got('555_pwm', {}, 'คุมความเร็วมอเตอร์') == {'std'}
