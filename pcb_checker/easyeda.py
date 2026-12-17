"""อ่านชื่อเส้นและอุปกรณ์จากไฟล์ต้นฉบับ EasyEDA (.json) เพราะ Gerber ของ EasyEDA ไม่มีข้อมูลนี้"""
import json
from collections import Counter
from dataclasses import dataclass, field, replace
from pathlib import Path

import numpy as np
from shapely import STRtree
from shapely.geometry import Point

UNIT = 0.254  # EasyEDA ใช้หน่วย 10 mil
LAYERS = {'1': ('top',), '2': ('bottom',), '11': ('top', 'bottom')}
MATCH_MM = 0.05      # ตำแหน่งต่างกันไม่เกินนี้ถือว่าเป็นจุดเดียวกัน
MIN_MATCH = 0.6      # จุดต้องตรงกันอย่างน้อยเท่านี้ถึงเชื่อว่าเป็นบอร์ดเดียวกัน


class DesignReadError(Exception):
    """อ่านไฟล์ต้นฉบับไม่ได้ ข้อความแสดงให้ผู้ใช้เห็นได้เลย"""


@dataclass(frozen=True, order=True)
class Pin:
    ref: str      # เช่น U1
    number: str
    value: str    # เบอร์อุปกรณ์หรือค่า
    func: str = ''  # ชื่อขา เช่น VO มีเฉพาะไฟล์ที่บอกไว้ (KiCad)
    at: tuple = field(default=None, compare=False)  # จุดกลาง pad (mm) ไม่มีเมื่อมาจากชุดข้อมูล


@dataclass
class Design:
    pins: dict = field(default_factory=dict)     # {ชื่อเส้น: [Pin]}
    anchors: list = field(default_factory=list)  # [(x, y)] จุดกลาง pad และ via ไว้เทียบกับ Gerber
    marks: list = field(default_factory=list)    # [(x, y, layers, net)] จุดที่รู้ชื่อเส้น
    boxes: dict = field(default_factory=dict)    # {ref: (x1, y1, x2, y2)} กรอบของ pad ทุกขา ไว้ตีกรอบอุปกรณ์


def read_design(path):
    path = Path(path)
    if not path.exists():
        raise DesignReadError(f'ไม่พบไฟล์ {path}')
    try:
        data = json.loads(path.read_text(encoding='utf-8-sig'))
        shapes, kind = data['shape'], str(data['head']['docType'])
    except (ValueError, KeyError, TypeError) as e:
        raise DesignReadError(f'{path.name} ไม่ใช่ไฟล์ต้นฉบับของ EasyEDA Standard') from e
    if kind != '3':
        raise DesignReadError(f'{path.name} ไม่ใช่ไฟล์ PCB ให้เปิดหน้า PCB แล้ว export ใหม่')
    design = Design()
    for shape in shapes:
        if shape.startswith('LIB~'):
            _part(shape, design)
        else:
            _shape(shape.split('~'), design)
    for net in design.pins:
        design.pins[net].sort()
    return design


def _part(text, design):
    head, *children = text.split('#@$')
    info = head.split('~')[3].split('`')
    info = dict(zip(info[::2], info[1::2]))
    children = [c.split('~') for c in children]
    label = {c[1]: c[10] for c in children if c[0] == 'TEXT' and len(c) > 10}
    value = info.get('BOM_Manufacturer Part') or label.get('N') or info.get('package', '')
    for c in children:
        _shape(c, design, label.get('P', '?'), value)


def _shape(c, design, ref=None, value=''):
    if c[0] == 'PAD':
        at, net, layers = _mm(c[2], c[3]), c[7], LAYERS.get(c[6], ())
        design.anchors.append(at)
        if ref:
            w, h = float(c[4]) * UNIT / 2, float(c[5]) * UNIT / 2
            old = design.boxes.get(ref, (at[0] - w, at[1] - h, at[0] + w, at[1] + h))
            design.boxes[ref] = (min(old[0], at[0] - w), min(old[1], at[1] - h), max(old[2], at[0] + w), max(old[3], at[1] + h))
        if net and ref:
            design.pins.setdefault(net, []).append(Pin(ref, c[8], value, at=at))
    elif c[0] == 'VIA':
        at, net, layers = _mm(c[1], c[2]), c[4], LAYERS['11']
        design.anchors.append(at)
    elif c[0] == 'TRACK':
        pts = c[4].split()
        if len(pts) < 4:
            return
        a, b = _mm(pts[0], pts[1]), _mm(pts[2], pts[3])
        at, net, layers = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2), c[3], LAYERS.get(c[2], ())
    else:
        return
    if net and layers:
        design.marks.append((*at, layers, net))


def _mm(x, y):
    return float(x) * UNIT, -float(y) * UNIT


def apply_design(board, design):
    """ใส่ชื่อเส้นและขาอุปกรณ์จาก design ลงใน board"""
    dx, dy = _offset(board, design)
    votes = {}
    trees = {}
    for layer in ('top', 'bottom'):
        idx = [i for i, p in enumerate(board.pieces) if p.layer == layer]
        trees[layer] = idx, STRtree([board.pieces[i].shape for i in idx])
    for x, y, layers, net in design.marks:
        for layer in layers:
            idx, tree = trees[layer]
            for g in {board.pieces[idx[i]].group for i in tree.query(Point(x + dx, y + dy), 'intersects')}:
                votes.setdefault(g, Counter())[net] += 1
    board.group_names.update({g: c.most_common(1)[0][0] for g, c in votes.items()})
    board.net_pins = {net: [replace(p, at=(p.at[0] + dx, p.at[1] + dy)) if p.at else p for p in pins]
                      for net, pins in design.pins.items()}
    board.part_boxes = {ref: (x1 + dx, y1 + dy, x2 + dx, y2 + dy) for ref, (x1, y1, x2, y2) in design.boxes.items()}


def _offset(board, design):
    """หาระยะเลื่อนระหว่างสองไฟล์ จากระยะที่ทำให้จุดกลาง pad และรูตรงกันมากที่สุด"""
    centers = [h.shape.centroid for h in board.holes] + [p.shape.centroid for p in board.pieces if p.kind == 'pad']
    ours = np.unique(np.round([(c.x, c.y) for c in centers], 2).reshape(-1, 2), axis=0)
    theirs = np.unique(np.round(design.anchors, 2).reshape(-1, 2), axis=0)
    if len(ours) and len(theirs):
        diff = (ours[:, None] - theirs[None]).reshape(-1, 2)
        bins, count = np.unique(np.round(diff / MATCH_MM), axis=0, return_counts=True)
        guess = bins[count.argmax()] * MATCH_MM
        near = diff[(np.abs(diff - guess) < 1.5 * MATCH_MM).all(axis=1)]
        if len(near) >= MIN_MATCH * len(theirs):
            return np.median(near, axis=0)
    if not len(theirs):
        raise DesignReadError('ไฟล์โปรเจกต์นี้ไม่มีอุปกรณ์หรือ pad เลย (ลายวาดเป็นรูปทรงอย่างเดียว) ให้อัปเฉพาะ Gerber แทน')
    raise DesignReadError('ไฟล์โปรเจกต์กับ Gerber เป็นคนละบอร์ด หรือแก้บอร์ดหลัง export ให้ export ใหม่ทั้งคู่')
