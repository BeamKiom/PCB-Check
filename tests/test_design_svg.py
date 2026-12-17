from xml.etree import ElementTree

import pytest

from design_cases import CASES, made
from pcb_checker.design.svg import render_svg

NS = '{http://www.w3.org/2000/svg}'


@pytest.mark.parametrize('circuit,extra', CASES)
def test_svg_has_every_part_and_wire(circuit, extra):
    t = made(circuit, extra)
    root = ElementTree.fromstring(render_svg(t))
    texts = [''.join(e.itertext()) for e in root.iter(NS + 'text')]
    for p in t.parts:
        if not p.lib_id.startswith('power:'):
            assert p.ref in texts and p.value in texts
    wires = [e for e in root.iter() if e.get('class') == 'wire']
    assert len(wires) == sum(len(w) - 1 for w in t.wires)
    steps = [int(e.get('data-step')) for e in root.iter() if e.get('class') in ('part', 'wire')]
    assert steps == sorted(steps) and len(set(steps)) == len(steps)
