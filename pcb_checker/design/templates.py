"""แม่แบบ 6 วงจร: วางอุปกรณ์และลากสายด้วยมือ (หน่วย G = 2.54 mm) พร้อมรายการเส้นที่ประกาศไว้เป็นความจริงทางไฟฟ้า
ทดสอบว่าสายที่วาดต่อกันตรงกับเส้นที่ประกาศ (drawn_nets) จึงมั่นใจได้ว่ารูปไม่ผิดจากวงจร"""
from collections import defaultdict
from dataclasses import dataclass, field

from ..easyeda import Pin
from .symbols import load, pin_at

G = 2.54
FOOTPRINTS = {
    'Device:R_US': 'Resistor_THT:R_Axial_DIN0207_L6.3mm_D2.5mm_P10.16mm_Horizontal',
    'Device:C': 'Capacitor_THT:C_Disc_D5.0mm_W2.5mm_P5.00mm',
    'Device:C_Polarized': 'Capacitor_THT:CP_Radial_D6.3mm_P2.50mm',
    'Device:R_Potentiometer': 'Potentiometer_THT:Potentiometer_Bourns_3386P_Vertical',
    'Device:LED': 'LED_THT:LED_D5.0mm',
    'Timer:NE555P': 'Package_DIP:DIP-8_W7.62mm',
    'Amplifier_Operational:LM358': 'Package_DIP:DIP-8_W7.62mm',
    'Regulator_Linear:LM317_TO-220': 'Package_TO_SOT_THT:TO-220-3_Vertical',
    'Transistor_FET:IRF740': 'Package_TO_SOT_THT:TO-220-3_Vertical',
    'Diode:1N4148': 'Diode_THT:D_DO-35_SOD27_P7.62mm_Horizontal',
    'Diode:1N5822': 'Diode_THT:D_DO-201AD_P15.24mm_Horizontal',
    'Connector:Screw_Terminal_01x02': 'TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-2_1x02_P5.00mm_Horizontal',
}
TITLES = {'555_astable': 'วงจรกำเนิดความถี่ 555', '555_monostable': 'วงจรตั้งเวลา 555', '555_pwm': 'วงจร PWM ปรับความเร็วมอเตอร์',
          'lm317': 'ภาคจ่ายไฟปรับได้ LM317', 'opamp_noninv': 'วงจรขยายแบบไม่กลับเฟส LM358', 'led': 'ไฟ LED'}


@dataclass
class Part:
    ref: str
    lib_id: str
    value: str
    footprint: str
    at: tuple            # mm
    rot: int = 0
    unit: int = 1
    mirror: str | None = None   # 'y' = กลับซ้ายขวา
    text_left: bool = False     # วางชื่อ/ค่าไว้ซ้ายของอุปกรณ์ (ด้านขวามีสายผ่าน)


@dataclass
class Label:
    text: str
    at: tuple
    rot: int = 0         # 0 = ข้อความไปทางขวา, 180 = ไปทางซ้าย


@dataclass
class Template:
    circuit: str
    parts: list
    nets: dict           # ชื่อเส้น → [(ref, เลขขา)]
    wires: list          # [[(x, y) mm, ...]] เรียงตามลำดับที่เล่นตอนวาด
    labels: list = field(default_factory=list)
    title: str = ''


def mm(p):
    return round(p[0] * G, 2), round(p[1] * G, 2)


class _B:
    def __init__(self, circuit, supply_net):
        self.parts, self.wires, self.labels = [], [], []
        self.syms = load()
        self.supply = supply_net
        self.circuit = circuit
        self.pwr = 0

    def part(self, ref, lib_id, value, at, rot=0, unit=1, mirror=None, text_left=False):
        self.parts.append(Part(ref, lib_id, value, FOOTPRINTS.get(lib_id, ''), mm(at), rot, unit, mirror, text_left))

    def pin(self, ref, number):
        sym_parts = [p for p in self.parts if p.ref == ref]
        sym = self.syms[sym_parts[0].lib_id]
        unit = sym.unit_of.get(number, 1)
        p = next(p for p in sym_parts if unit in (0, p.unit))
        return pin_at(sym, number, p.at, p.rot, p.mirror)

    def wire(self, *points):
        self.wires.append([self.pin(*p) if isinstance(p[0], str) else mm(p) for p in points])

    def vcc(self, at):
        self.pwr += 1
        self.part(f'#PWR{self.pwr:02d}', 'power:VCC', self.supply, at)

    def gnd(self, at):
        self.pwr += 1
        self.part(f'#PWR{self.pwr:02d}', 'power:GNDREF', 'GND', at)

    def label(self, text, at, rot=0):
        self.labels.append(Label(text, mm(at), rot))

    def power_in(self, at=(20, 24)):
        """J1 ขั้วต่อไฟเข้า (ขา 1 ไฟบวก, ขา 2 GND) ที่มุมบนซ้าย"""
        x, y = at
        self.part('J1', 'Connector:Screw_Terminal_01x02', 'ไฟเข้า', at, mirror='y')
        self.wire(('J1', '1'), (x + 4, y))
        self.vcc((x + 4, y))
        self.wire(('J1', '2'), (x + 4, y + 1), (x + 4, y + 3))
        self.gnd((x + 4, y + 3))

    def done(self, nets, title):
        return Template(self.circuit, self.parts, nets, self.wires, self.labels, title)


def _v(volts):
    return f'+{volts:g}V'


def _555_core(b, values):
    """NE555 ที่ (40, 32) G: VCC/RESET/GND/CV + ไฟเลี้ยงจาก J1 ใช้ร่วมกันทั้ง 3 วงจร"""
    b.power_in()
    b.part('U1', 'Timer:NE555P', 'NE555P', (40, 32))
    b.wire(('U1', '8'), (40, 24))                 # ขา 8 ขึ้นไปหาไฟเลี้ยง
    b.vcc((40, 24))
    b.wire(('U1', '4'), (33, 34), (33, 26), (40, 26))   # RESET ต่อไฟเลี้ยง
    b.part('C2', 'Device:C', values['C2'], (29, 33.5))
    b.wire(('U1', '5'), ('C2', '1'))              # CV ลงตัวเก็บประจุ
    b.wire(('C2', '2'), (29, 36))
    b.gnd((29, 36))
    b.wire(('U1', '1'), (40, 38))
    b.gnd((40, 38))


def _led_out(b, values, at=(56, 30)):
    """ไฟแสดงสถานะที่ขาออก: ป้าย OUT → R3 → D1 → GND"""
    x, y = at
    b.wire(('U1', '3'), (47, 30))
    b.label('OUT', (47, 30))
    b.label('OUT', (x - 2, y), 180)
    b.part('R3', 'Device:R_US', values['R3'], (x + 1.5, y), rot=90)
    b.wire((x - 2, y), ('R3', '1'))
    b.part('D1', 'Device:LED', values['D1'], (x + 4, y + 3.5), rot=90)
    b.wire(('R3', '2'), (x + 4, y), ('D1', '2'))
    b.wire(('D1', '1'), (x + 4, y + 6))
    b.gnd((x + 4, y + 6))


def _astable(b, values, spec):
    _555_core(b, values)
    b.part('R1', 'Device:R_US', values['R1'], (50, 26.5))
    b.wire(('R1', '1'), (50, 24), (40, 24))
    b.part('R2', 'Device:R_US', values['R2'], (50, 33.5))
    b.wire(('U1', '7'), ('R2', '1'))
    b.wire(('R1', '2'), ('R2', '1'))
    b.part('C1', 'Device:C', values['C1'], (50, 39.5))
    b.wire(('R2', '2'), ('C1', '1'))
    b.wire(('C1', '2'), (50, 42))
    b.gnd((50, 42))
    b.wire(('U1', '6'), (47, 34), (47, 36), (50, 36))
    b.label('THR', (47, 36), 180)
    b.wire(('U1', '2'), (31, 30))
    b.label('THR', (31, 30), 180)
    _led_out(b, values)
    v = _v(spec['supply_v'])
    return b.done({v: [('J1', '1'), ('U1', '8'), ('U1', '4'), ('R1', '1')],
                   'GND': [('J1', '2'), ('U1', '1'), ('C2', '2'), ('C1', '2'), ('D1', '1')],
                   'DIS': [('U1', '7'), ('R1', '2'), ('R2', '1')],
                   'THR': [('U1', '6'), ('U1', '2'), ('R2', '2'), ('C1', '1')],
                   'CV': [('U1', '5'), ('C2', '1')], 'OUT': [('U1', '3'), ('R3', '1')],
                   'LED': [('R3', '2'), ('D1', '2')]}, TITLES['555_astable'])


def _monostable(b, values, spec):
    _555_core(b, values)
    b.part('R1', 'Device:R_US', values['R1'], (50, 26.5))
    b.wire(('R1', '1'), (50, 24), (40, 24))
    b.part('C1', 'Device:C', values['C1'], (50, 39.5))
    b.wire(('R1', '2'), ('C1', '1'))
    b.wire(('U1', '7'), (50, 32))
    b.wire(('U1', '6'), (50, 34))
    b.wire(('C1', '2'), (50, 42))
    b.gnd((50, 42))
    # ขาเริ่ม (TRIG) ดึงขึ้นด้วย R2 รับสัญญาณจาก J2 (กดต่อลงกราวด์เพื่อเริ่มนับ)
    b.part('R2', 'Device:R_US', values['R2'], (31, 27.5))
    b.wire(('R2', '1'), (31, 24.5))
    b.vcc((31, 24.5))
    b.part('J2', 'Connector:Screw_Terminal_01x02', 'สัญญาณเริ่ม', (22, 30), mirror='y')
    b.wire(('U1', '2'), (31, 30))
    b.wire(('R2', '2'), (31, 30))
    b.wire(('J2', '1'), (31, 30))
    b.wire(('J2', '2'), (26, 31), (26, 33))
    b.gnd((26, 33))
    _led_out(b, values)
    v = _v(spec['supply_v'])
    return b.done({v: [('J1', '1'), ('U1', '8'), ('U1', '4'), ('R1', '1'), ('R2', '1')],
                   'GND': [('J1', '2'), ('J2', '2'), ('U1', '1'), ('C2', '2'), ('C1', '2'), ('D1', '1')],
                   'THR': [('U1', '7'), ('U1', '6'), ('R1', '2'), ('C1', '1')],
                   'TRIG': [('U1', '2'), ('R2', '2'), ('J2', '1')],
                   'CV': [('U1', '5'), ('C2', '1')], 'OUT': [('U1', '3'), ('R3', '1')],
                   'LED': [('R3', '2'), ('D1', '2')]}, TITLES['555_monostable'])


def _pwm(b, values, spec):
    _555_core(b, values)
    b.part('R1', 'Device:R_US', values['R1'], (50, 26.5))
    b.wire(('R1', '1'), (50, 24), (40, 24))
    b.wire(('U1', '7'), (52, 32))
    b.wire(('R1', '2'), (50, 32))
    # ชาร์จผ่าน D1 ไปปลาย 3 ของ RV1, คายจากปลาย 1 ผ่าน D2 แกนกลางต่อ THR
    b.part('D2', 'Diode:1N4148', values['D2'], (55.5, 30))
    b.part('D1', 'Diode:1N4148', values['D1'], (55.5, 38), rot=180)
    b.wire((52, 30), (52, 38))
    b.wire((52, 30), ('D2', '1'))
    b.wire((52, 38), ('D1', '2'))
    b.part('RV1', 'Device:R_Potentiometer', values['RV1'], (62, 34), mirror='y')
    b.wire(('D2', '2'), (62, 30), ('RV1', '1'))
    b.wire(('D1', '1'), (62, 38), ('RV1', '3'))
    b.wire(('U1', '6'), ('RV1', '2'))
    b.part('C1', 'Device:C', values['C1'], (47, 37.5))
    b.wire((47, 34), ('C1', '1'))
    b.wire(('C1', '2'), (47, 40))
    b.gnd((47, 40))
    b.wire(('U1', '2'), (31, 30))
    b.label('THR', (31, 30), 180)
    b.label('THR', (47, 34), 180)
    # ขาออกขับเกต MOSFET มอเตอร์ต่อระหว่างไฟเลี้ยงกับเดรน ไดโอด D3 คร่อมมอเตอร์
    b.wire(('U1', '3'), (47, 30))
    b.label('OUT', (47, 30))
    b.label('OUT', (70, 40), 180)
    b.part('R2', 'Device:R_US', values['R2'], (72.5, 40), rot=90)
    b.wire((70, 40), ('R2', '1'))
    b.part('Q1', 'Transistor_FET:IRF740', values['Q1'], (80, 40))
    b.wire(('R2', '2'), ('Q1', '1'))
    b.part('R3', 'Device:R_US', values['R3'], (76, 42.5))
    b.wire((76, 40), ('R3', '1'))
    b.wire(('R3', '2'), (76, 45))
    b.gnd((76, 45))
    b.wire(('Q1', '3'), (81, 45))
    b.gnd((81, 45))
    b.part('J2', 'Connector:Screw_Terminal_01x02', 'มอเตอร์', (86, 32))
    b.wire(('Q1', '2'), (81, 33), ('J2', '2'))
    b.part('D3', 'Diode:1N5822', values['D3'], (79, 31.5), rot=270, text_left=True)
    b.wire(('D3', '2'), (81, 33))
    b.wire(('D3', '1'), (79, 28))
    b.vcc((79, 28))
    b.wire(('J2', '1'), (82, 32), (82, 29), (79, 29))
    v = _v(spec['supply_v'])
    return b.done({v: [('J1', '1'), ('U1', '8'), ('U1', '4'), ('R1', '1'), ('D3', '1'), ('J2', '1')],
                   'GND': [('J1', '2'), ('U1', '1'), ('C2', '2'), ('C1', '2'), ('R3', '2'), ('Q1', '3')],
                   'DIS': [('U1', '7'), ('R1', '2'), ('D2', '1'), ('D1', '2')],
                   'N1': [('D1', '1'), ('RV1', '3')], 'N2': [('D2', '2'), ('RV1', '1')],
                   'THR': [('U1', '6'), ('U1', '2'), ('RV1', '2'), ('C1', '1')],
                   'CV': [('U1', '5'), ('C2', '1')], 'OUT': [('U1', '3'), ('R2', '1')],
                   'GATE': [('R2', '2'), ('Q1', '1'), ('R3', '1')],
                   'DRAIN': [('Q1', '2'), ('D3', '2'), ('J2', '2')]}, TITLES['555_pwm'])


def _lm317(b, values, spec):
    vin = _v(spec['vin_v'])
    b.part('J1', 'Connector:Screw_Terminal_01x02', 'ไฟเข้า', (20, 30), mirror='y')
    b.part('U1', 'Regulator_Linear:LM317_TO-220', 'LM317', (40, 30))
    b.part('C1', 'Device:C', values['C1'], (30, 32.5))
    b.wire(('J1', '1'), (30, 30))
    b.wire((30, 30), ('U1', '3'))
    b.wire((30, 30), ('C1', '1'))
    b.wire(('C1', '2'), (30, 35))
    b.gnd((30, 35))
    b.wire(('J1', '2'), (24, 31), (24, 35))
    b.gnd((24, 35))
    b.part('R1', 'Device:R_US', values['R1'], (48, 31.5))
    b.part('C2', 'Device:C', values['C2'], (54, 32.5))
    b.part('J2', 'Connector:Screw_Terminal_01x02', 'ไฟออก', (62, 30))
    b.wire(('U1', '2'), ('R1', '1'))
    b.wire(('R1', '1'), (54, 30))
    b.wire((54, 30), ('J2', '1'))
    b.wire((54, 30), ('C2', '1'))
    b.wire(('C2', '2'), (54, 35))
    b.gnd((54, 35))
    b.wire(('J2', '2'), (58, 31), (58, 34))
    b.gnd((58, 34))
    b.wire(('U1', '1'), (44, 33))
    b.wire((44, 33), ('R1', '2'))
    nets = {vin: [('J1', '1'), ('C1', '1'), ('U1', '3')],
            'GND': [('J1', '2'), ('C1', '2'), ('C2', '2'), ('J2', '2')],
            'VOUT': [('U1', '2'), ('R1', '1'), ('C2', '1'), ('J2', '1')],
            'ADJ': [('U1', '1'), ('R1', '2')]}
    top = 33          # ปลายล่างของเส้น ADJ ที่ x = 44
    if 'R2' in values:
        b.part('R2', 'Device:R_US', values['R2'], (44, top + 2.5))
        b.wire((44, top), ('R2', '1'))
        nets['ADJ'].append(('R2', '1'))
        top += 4
    if 'RV1' in values:
        b.part('RV1', 'Device:R_Potentiometer', values['RV1'], (44, top + 3), mirror='y')
        b.wire((44, top), ('RV1', '1'))
        b.wire(('RV1', '3'), (44, top + 6))
        b.gnd((44, top + 6))
        b.wire(('RV1', '2'), (41, top + 3), (41, top + 5), (44, top + 5))   # แกนกลางต่อปลายล่าง = ปรับค่า
        if 'R2' in values:
            nets['N1'] = [('R2', '2'), ('RV1', '1')]
        else:
            nets['ADJ'].append(('RV1', '1'))
        nets['GND'] += [('RV1', '3'), ('RV1', '2')]
    else:
        b.wire(('R2', '2'), (44, top + 1))
        b.gnd((44, top + 1))
        nets['GND'].append(('R2', '2'))
    return b.done(nets, TITLES['lm317'])


def _opamp(b, values, spec):
    v = _v(spec['supply_v'])
    b.power_in()
    b.part('U1', 'Amplifier_Operational:LM358', 'LM358', (45, 30), unit=1)
    b.part('U1', 'Amplifier_Operational:LM358', 'LM358', (30, 42), unit=3)
    b.wire(('U1', '8'), (29, 37))
    b.vcc((29, 37))
    b.wire(('U1', '4'), (29, 47))
    b.gnd((29, 47))
    b.part('C1', 'Device:C', values['C1'], (37, 42))
    b.wire(('C1', '1'), (37, 38), (29, 38))
    b.wire(('C1', '2'), (37, 45))
    b.gnd((37, 45))
    b.part('J2', 'Connector:Screw_Terminal_01x02', 'สัญญาณเข้า', (28, 29), mirror='y')
    b.wire(('J2', '1'), ('U1', '3'))
    b.wire(('J2', '2'), (32, 30), (32, 32))
    b.gnd((32, 32))
    b.part('J3', 'Connector:Screw_Terminal_01x02', 'สัญญาณออก', (60, 30))
    b.wire(('U1', '1'), (52, 30))
    b.wire((52, 30), ('J3', '1'))
    b.wire(('J3', '2'), (57, 31), (57, 33))
    b.gnd((57, 33))
    nets = {v: [('J1', '1'), ('U1', '8'), ('C1', '1')],
            'GND': [('J1', '2'), ('U1', '4'), ('C1', '2'), ('J2', '2'), ('J3', '2')],
            'IN': [('J2', '1'), ('U1', '3')], 'FB': [('U1', '2')], 'OUT': [('U1', '1'), ('J3', '1')]}
    if 'R1' not in values:   # บัฟเฟอร์: ขาออกต่อขาลบตรง ๆ
        b.wire(('U1', '2'), (41, 31), (41, 35), (52, 35), (52, 30))
        nets['OUT'] += nets.pop('FB')
        return b.done(nets, TITLES['opamp_noninv'])
    b.wire(('U1', '2'), (41, 31), (41, 36))
    b.part('R1', 'Device:R_US', values['R1'], (41, 38.5))
    b.wire((41, 36), ('R1', '1'))
    b.wire(('R1', '2'), (41, 41))
    b.gnd((41, 41))
    nets['FB'].append(('R1', '1'))
    nets['GND'].append(('R1', '2'))
    chain = [r for r in ('R2', 'RV1') if r in values]   # Rf: ตัวคงที่ และ/หรือ ตัวปรับค่า ต่ออนุกรมบนแนว y = 36
    x, prev = 41, None
    for k, ref in enumerate(chain):
        cx = 44.5 + 5 * k
        lib = 'Device:R_US' if ref == 'R2' else 'Device:R_Potentiometer'
        b.part(ref, lib, values[ref], (cx, 36), rot=90)
        b.wire((x, 36), (ref, '1'))
        if prev:
            nets['N1'] = [prev, (ref, '1')]
        else:
            nets['FB'].append((ref, '1'))
        if ref == 'RV1':   # แกนกลางต่อปลาย 3 = ต่อแบบปรับค่า
            b.wire(('RV1', '2'), (cx + 1.5, 34.5), ('RV1', '3'))
            nets['OUT'].append(('RV1', '2'))
        prev = (ref, '2' if ref == 'R2' else '3')
        x = cx + 1.5
    nets['OUT'].append(prev)
    b.wire(prev, (52, 36), (52, 30))
    return b.done(nets, TITLES['opamp_noninv'])


def _led(b, values, spec):
    v = _v(spec['supply_v'])
    b.part('J1', 'Connector:Screw_Terminal_01x02', 'ไฟเข้า', (20, 30), mirror='y')
    b.part('R1', 'Device:R_US', values['R1'], (27.5, 30), rot=90)
    b.part('D1', 'Device:LED', values['D1'], (32, 33), rot=90)
    b.wire(('J1', '1'), ('R1', '1'))
    b.wire(('R1', '2'), (32, 30), ('D1', '2'))
    b.wire(('D1', '1'), (32, 36))
    b.gnd((32, 36))
    b.wire(('J1', '2'), (24, 31), (24, 33))
    b.gnd((24, 33))
    return b.done({v: [('J1', '1'), ('R1', '1')], 'LED': [('R1', '2'), ('D1', '2')],
                   'GND': [('D1', '1'), ('J1', '2')]}, TITLES['led'])


BUILD = {'555_astable': _astable, '555_monostable': _monostable, '555_pwm': _pwm,
         'lm317': _lm317, 'opamp_noninv': _opamp, 'led': _led}


def template(circuit, picked, spec):
    supply = spec.get('supply_v') or spec.get('vin_v')
    return BUILD[circuit](_B(circuit, _v(supply)), dict(picked.values), spec)


# ---------- เรขาคณิต: แยกสายเป็นท่อน ตัดท่อนที่มีจุดต่อตรงกลาง หาเส้นจากรูป ----------

def pins_of(t):
    """[(ref, เลขขา, (x, y))] ของทุกขาที่วางบนแผ่น (รวมสัญลักษณ์ไฟเลี้ยง)"""
    syms = load()
    out = []
    for p in t.parts:
        sym = syms[p.lib_id]
        for n in sym.pins:
            if sym.unit_of[n] in (0, p.unit):
                out.append((p.ref, n, pin_at(sym, n, p.at, p.rot, p.mirror)))
    return out


def _on(p, a, b):
    """p อยู่บนท่อน a–b (รวมปลาย) แนวตั้งหรือแนวนอนเท่านั้น"""
    if a[0] == b[0] == p[0]:
        return min(a[1], b[1]) <= p[1] <= max(a[1], b[1])
    if a[1] == b[1] == p[1]:
        return min(a[0], b[0]) <= p[0] <= max(a[0], b[0])
    return False


def segments(t):
    """ท่อนสายตรง [(a, b, ลำดับสาย)] ตัดที่ทุกจุดต่อ (ปลายสายอื่น ปลายขา ป้าย) ที่อยู่กลางท่อน"""
    raw = [(w[i], w[i + 1], n) for n, w in enumerate(t.wires) for i in range(len(w) - 1) if w[i] != w[i + 1]]
    stops = {p for a, b, _ in raw for p in (a, b)} | {p for *_, p in pins_of(t)} | {lb.at for lb in t.labels}
    out = []
    for a, b, n in raw:
        inside = sorted((p for p in stops if p not in (a, b) and _on(p, a, b)),
                        key=lambda p: abs(p[0] - a[0]) + abs(p[1] - a[1]))
        pts = [a, *inside, b]
        out += [(pts[i], pts[i + 1], n) for i in range(len(pts) - 1)]
    return out


def _counts(t):
    count = defaultdict(int)
    for a, b, _ in segments(t):
        count[a] += 1
        count[b] += 1
    for *_, p in pins_of(t):
        count[p] += 1
    return count


def junctions(t):
    """จุดที่มีของมาเจอกันตั้งแต่ 3 อย่าง (ปลายท่อนสาย + ปลายขา) ต้องวาดจุดต่อ"""
    return sorted(p for p, n in _counts(t).items() if n >= 3)


def dangling(t):
    """ปลายสายที่ไม่ได้ต่อกับอะไรเลย"""
    count = _counts(t)
    labels = {lb.at for lb in t.labels}
    return sorted(p for a, b, _ in segments(t) for p in (a, b) if count[p] == 1 and p not in labels)


def drawn_nets(t):
    """หาเส้นจากรูป: [{(ref, ขา)}] ไม่รวมสัญลักษณ์ไฟเลี้ยง (#PWR) แต่ใช้มันเชื่อมเส้นชื่อเดียวกัน"""
    parent = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def join(a, b):
        parent[find(a)] = find(b)

    for a, b, _ in segments(t):
        join(('pt', a), ('pt', b))
    value = {p.ref: p.value for p in t.parts}
    for ref, n, p in pins_of(t):
        join(('pin', ref, n), ('pt', p))
        if ref.startswith('#'):
            join(('pin', ref, n), ('power', value[ref]))
    for lb in t.labels:
        join(('pt', lb.at), ('label', lb.text))
    groups = defaultdict(set)
    for ref, n, _ in pins_of(t):
        if not ref.startswith('#'):
            groups[find(('pin', ref, n))].add((ref, n))
    return list(groups.values())


def net_pins(t):
    """เส้นที่ประกาศ → {ชื่อเส้น: [Pin]} รูปแบบเดียวกับที่ find_circuits / check_wiring ใช้"""
    syms = load()
    value = {p.ref: p.value for p in t.parts}
    lib = {p.ref: p.lib_id for p in t.parts}
    return {net: [Pin(ref, n, value[ref], syms[lib[ref]].names.get(n, '')) for ref, n in pins]
            for net, pins in t.nets.items()}
