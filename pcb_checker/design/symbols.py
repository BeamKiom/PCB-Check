"""สัญลักษณ์อุปกรณ์ (คัดลอกจาก schematic ของผู้ใช้ + LED ที่เขียนเอง) และตำแหน่งปลายขา"""
import math
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from .sexpr import dump, find, find_all, parse

FILE = Path(__file__).with_name('symbols.kicad_sym')

LED = '''(symbol "Device:LED"
	(pin_numbers (hide yes))
	(pin_names (offset 1.016) (hide yes))
	(exclude_from_sim no)
	(in_bom yes)
	(on_board yes)
	(property "Reference" "D" (at 0 2.54 0) (effects (font (size 1.27 1.27))))
	(property "Value" "LED" (at 0 -2.54 0) (effects (font (size 1.27 1.27))))
	(property "Footprint" "" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))
	(property "Datasheet" "~" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))
	(property "Description" "Light emitting diode" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))
	(symbol "LED_0_1"
		(polyline (pts (xy -1.27 -1.27) (xy -1.27 1.27)) (stroke (width 0.254) (type default)) (fill (type none)))
		(polyline (pts (xy -1.27 0) (xy 1.27 0)) (stroke (width 0) (type default)) (fill (type none)))
		(polyline (pts (xy 1.27 -1.27) (xy 1.27 1.27) (xy -1.27 0) (xy 1.27 -1.27)) (stroke (width 0.254) (type default)) (fill (type none)))
		(polyline (pts (xy -3.048 -0.762) (xy -4.572 -2.286) (xy -3.81 -2.286) (xy -4.572 -2.286) (xy -4.572 -1.524)) (stroke (width 0) (type default)) (fill (type none)))
		(polyline (pts (xy -1.778 -0.762) (xy -3.302 -2.286) (xy -2.54 -2.286) (xy -3.302 -2.286) (xy -3.302 -1.524)) (stroke (width 0) (type default)) (fill (type none)))
	)
	(symbol "LED_1_1"
		(pin passive line (at -3.81 0 0) (length 2.54) (name "K" (effects (font (size 1.27 1.27)))) (number "1" (effects (font (size 1.27 1.27)))))
		(pin passive line (at 3.81 0 180) (length 2.54) (name "A" (effects (font (size 1.27 1.27)))) (number "2" (effects (font (size 1.27 1.27)))))
	)
	(embedded_fonts no)
)'''


@dataclass
class Symbol:
    lib_id: str
    tree: list
    pins: dict        # เลขขา → (x, y) ในไลบรารี (y ชี้ขึ้น)
    names: dict       # เลขขา → ชื่อขา
    unit_of: dict     # เลขขา → unit (0 = ทุก unit)
    units: int

    @property
    def text(self):
        return dump(self.tree)


def _symbol(tree):
    pins, names, unit_of, units = {}, {}, {}, 1
    for sub in find_all(tree, 'symbol'):
        m = re.search(r'_(\d+)_(\d+)$', sub[1])
        unit = int(m[1]) if m else 0
        units = max(units, unit)
        for p in find_all(sub, 'pin'):
            at, num, name = find(p, 'at'), find(p, 'number'), find(p, 'name')
            pins[num[1]] = (float(at[1]), float(at[2]))
            names[num[1]] = name[1] if name[1] != '~' else ''
            unit_of[num[1]] = unit
    return Symbol(tree[1], tree, pins, names, unit_of, units)


@lru_cache(maxsize=1)
def load():
    """lib_id → Symbol"""
    trees = parse('(lib ' + FILE.read_text(encoding='utf-8') + LED + ')')[1:]
    return {t[1]: _symbol(t) for t in trees}


def rotate(x, y, rot):
    """หมุนจุดในพิกัดแผ่น (y ชี้ลง) ทวนเข็มตามที่เห็นบนจอ rot องศา (0/90/180/270) แบบ KiCad"""
    r = math.radians(rot)
    c, s = round(math.cos(r)), round(math.sin(r))
    return x * c + y * s, -x * s + y * c


def pin_at(sym, number, at, rot=0, mirror=None):
    x, y = sym.pins[number]
    y = -y                       # ไลบรารี y ชี้ขึ้น แผ่น schematic y ชี้ลง
    if mirror == 'y':            # กลับซ้ายขวา
        x = -x
    elif mirror == 'x':          # กลับบนล่าง
        y = -y
    dx, dy = rotate(x, y, rot)
    return round(at[0] + dx, 2), round(at[1] + dy, 2)
