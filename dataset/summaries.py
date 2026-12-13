"""ตัวอย่างงานสรุป: สุ่มผลตรวจ แล้วเขียนคำตอบจากแม่แบบหลายสำนวน"""
from pcb_checker.llm_format import LAYERS, RULES
from pcb_checker.rules import Limits, required_width

L = Limits.load()
NAMES = {'power': ['+12V', '+5V', 'VIN', 'VBUS', 'VCC', '+3V3', 'VBAT', 'SW', 'OUT1', 'MA+', '24V'],
         'any': ['GND', 'SDA', 'SCL', 'TX', 'RX', '+5V', 'N$12', 'U1_3', 'LED1', 'Net-(U1-FB)', 'EN', 'PWM', None, None]}
TEMPLATES = {
    'power_width': ['เส้นไฟ {net} {layer}กว้าง {m} mm ควรกว้างอย่างน้อย {r} mm{n}',
                    '{net} {layer}แคบไป ({m} mm) ขยายเส้นเป็น {r} mm ขึ้นไป{n}'],
    'copper_gap': ['{net} {layer}อยู่ชิดทองแดงเส้นอื่นแค่ {m} mm ควรห่างอย่างน้อย {r} mm{n}',
                   'เว้นระยะ {net} {layer}จากเส้นข้างเคียงเป็น {r} mm ขึ้นไป ตอนนี้ {m} mm{n}'],
    'hole_gap': ['{net} {layer}ใกล้รูเจาะเกินไป ห่าง {m} mm ควรห่างอย่างน้อย {r} mm{n}',
                 'ขยับ {net} {layer}ออกจากรูเจาะเป็น {r} mm ขึ้นไป ตอนนี้ {m} mm{n}'],
    'ring': ['วงทองแดงรอบรูของ {net} {layer}เหลือ {m} mm ควรมีอย่างน้อย {r} mm{n}',
             'ขยาย pad ของ {net} {layer}ให้วงรอบรูหนา {r} mm ขึ้นไป ตอนนี้ {m} mm{n}'],
    'edge_gap': ['{net} {layer}ใกล้ขอบบอร์ด {m} mm ควรห่างอย่างน้อย {r} mm{n}',
                 'ขยับ {net} {layer}ให้ห่างขอบบอร์ด {r} mm ขึ้นไป ตอนนี้ {m} mm{n}']}


def _required(rule, rng):
    return {'power_width': lambda: required_width(rng.choice([.5, 1, 1.5, 2, 3, 5]), L),
            'copper_gap': lambda: L.copper_gap_mm, 'edge_gap': lambda: L.edge_gap_mm,
            'hole_gap': lambda: rng.choice([L.via_hole_gap_mm, L.pth_hole_gap_mm]),
            'ring': lambda: rng.choice([L.via_ring_mm, L.pth_ring_mm])}[rule]()


def make_summary(rng):
    """คืน (facts, คำตอบ)"""
    if rng.random() < .12:
        return [], 'ไม่พบปัญหาในข้อที่ตรวจ'
    found = {}
    for _ in range(rng.randint(1, 6)):
        rule = rng.choice(list(RULES))
        net = rng.choice(NAMES['power' if rule == 'power_width' else 'any'])
        layer, need = rng.choice(list(LAYERS)), round(_required(rule, rng), 2)
        low = .5 if rule == 'power_width' else 0
        measured = round(need * rng.uniform(low * .4, .93), 2)
        if measured < need:
            found[rule, net, layer] = dict(rule=rule, net=net, layer=layer, measured=measured, required=need,
                                           count=rng.choice([1, 1, 1, 2, 3, 5, 8, 14]))
    rank = list(RULES)
    found = sorted(found.values(), key=lambda f: (rank.index(f['rule']), f['measured'] / f['required']))
    style = rng.randrange(2)
    return found, '\n'.join(f'{n}. ' + TEMPLATES[f['rule']][style].format(
        net=f['net'] or 'เส้นไม่ทราบชื่อ', layer=LAYERS[f['layer']], m=f'{f["measured"]:.2f}', r=f'{f["required"]:.2f}',
        n=f' ({f["count"]} จุด)' if f['count'] > 1 else '') for n, f in enumerate(found, 1))
