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
    'Diode:1N4007': 'Diode_THT:D_DO-41_SOD81_P10.16mm_Horizontal',
    'Diode_Bridge:KBU6A': 'Diode_THT:Diode_Bridge_Vishay_KBU',
    'Regulator_Linear:LM78xx_TO-220': 'Package_TO_SOT_THT:TO-220-3_Vertical',
    'Switch:SW_Push': 'Button_Switch_THT:SW_PUSH_6mm',
    'Connector:Screw_Terminal_01x02': 'TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-2_1x02_P5.00mm_Horizontal',
}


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
    block: str = 'core'         # ก้อนที่อยู่ ใช้ตอนจัดผัง


@dataclass
class Label:
    text: str
    at: tuple
    rot: int = 0         # 0 = ข้อความไปทางขวา, 180 = ไปทางซ้าย
    block: str = 'core'


@dataclass
class Template:
    circuit: str
    parts: list
    nets: dict           # ชื่อเส้น → [(ref, เลขขา)]
    wires: list          # [[(x, y) mm, ...]] เรียงตามลำดับที่เล่นตอนวาด
    labels: list = field(default_factory=list)
    title: str = ''
    title_en: str = ''
    wire_blocks: list = field(default_factory=list)   # ก้อนของสายแต่ละเส้น คู่กับ wires


def mm(p):
    return round(p[0] * G, 2), round(p[1] * G, 2)


class _B:
    def __init__(self, circuit, supply_net, split=False):
        self.parts, self.wires, self.labels, self.wire_blocks = [], [], [], []
        self.split, self.block = split, 'core'   # split = แยกก้อน ต่อกันด้วยป้ายแทนสาย
        self.syms = load()
        self.supply = supply_net
        self.circuit = circuit
        self.pwr = 0

    def part(self, ref, lib_id, value, at, rot=0, unit=1, mirror=None, text_left=False):
        self.parts.append(Part(ref, lib_id, value, FOOTPRINTS.get(lib_id, ''), mm(at), rot, unit, mirror, text_left, self.block))

    def pin(self, ref, number):
        sym_parts = [p for p in self.parts if p.ref == ref]
        sym = self.syms[sym_parts[0].lib_id]
        unit = sym.unit_of.get(number, 1)
        p = next(p for p in sym_parts if unit in (0, p.unit))
        return pin_at(sym, number, p.at, p.rot, p.mirror)

    def wire(self, *points):
        self.wires.append([self.pin(*p) if isinstance(p[0], str) else mm(p) for p in points])
        self.wire_blocks.append(self.block)

    def link(self, name, a, b, via=()):
        """ต่อข้ามก้อน a = (ก้อน, จุด, ทิศของป้าย 1 ขวา/-1 ซ้าย) ผังเดิมลากสายตรง ผังแยกก้อนใช้ป้าย
        (เส้นไฟเลี้ยงใช้สัญลักษณ์ไฟแทนป้าย)"""
        now = self.block
        if not self.split:
            self.wire(a[1], *via, b[1])
            return
        for block, at, side in (a, b):
            self.block = block
            x, y = self.pin(*at) if isinstance(at[0], str) else mm(at)
            end = round(x / G + 2 * side, 4), round(y / G, 4)
            self.wire(at, end)
            if name.startswith('+'):
                self.vcc(end)
            else:
                self.label(name, end, 0 if side > 0 else 180)
        self.block = now

    def vcc(self, at):
        self.pwr += 1
        self.part(f'#PWR{self.pwr:02d}', 'power:VCC', self.supply, at)

    def gnd(self, at):
        self.pwr += 1
        self.part(f'#PWR{self.pwr:02d}', 'power:GNDREF', 'GND', at)

    def label(self, text, at, rot=0):
        self.labels.append(Label(text, mm(at), rot, self.block))

    def power_in(self, at=(20, 24)):
        """J1 ขั้วต่อไฟเข้า (ขา 1 ไฟบวก, ขา 2 GND) ที่มุมบนซ้าย"""
        x, y = at
        self.block = 'in'
        self.part('J1', 'Connector:Screw_Terminal_01x02', 'PWR_IN', at, mirror='y')
        self.wire(('J1', '1'), (x + 4, y))
        self.vcc((x + 4, y))
        self.wire(('J1', '2'), (x + 4, y + 1), (x + 4, y + 3))
        self.gnd((x + 4, y + 3))
        self.block = 'core'

    def done(self, nets):
        return Template(self.circuit, self.parts, nets, self.wires, self.labels, wire_blocks=self.wire_blocks)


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


def _led_out(b, values, at=(56, 30), alternate=False):
    """ไฟแสดงสถานะที่ขาออก: ป้าย OUT → R3 → D1 → GND  alternate: ไฟเลี้ยง → R4 → D2 → OUT ติดตอนขาออกต่ำ"""
    x, y = at
    b.wire(('U1', '3'), (47, 30))
    b.label('OUT', (47, 30))
    b.block = 'out'
    b.label('OUT', (x - 2, y), 180)
    b.part('R3', 'Device:R_US', values['R3'], (x + 1.5, y), rot=90)
    b.wire((x - 2, y), ('R3', '1'))
    b.part('D1', 'Device:LED', values['D1'], (x + 4, y + 3.5), rot=90)
    b.wire(('R3', '2'), (x + 4, y), ('D1', '2'))
    b.wire(('D1', '1'), (x + 4, y + 6))
    b.gnd((x + 4, y + 6))
    nets = {'OUT': [('U1', '3'), ('R3', '1')], 'LED': [('R3', '2'), ('D1', '2')]}
    if alternate:
        b.part('R4', 'Device:R_US', values['R4'], (x - 1, y - 9.5))
        b.part('D2', 'Device:LED', values['D2'], (x - 1, y - 5), rot=90)
        b.wire((x - 1, y - 12), ('R4', '1'))
        b.vcc((x - 1, y - 12))
        b.wire(('R4', '2'), ('D2', '2'))
        b.wire(('D2', '1'), (x - 1, y))
        nets['OUT'].append(('D2', '1'))
        nets['LED2'] = [('R4', '2'), ('D2', '2')]
    b.block = 'core'
    return nets


def _astable(b, values, spec, variant):
    _555_core(b, values)
    b.part('R1', 'Device:R_US', values['R1'], (50, 26.5))
    b.wire(('R1', '1'), (50, 24), (40, 24))
    b.part('R2', 'Device:R_US', values['R2'], (50, 33.5))
    b.wire(('U1', '7'), ('R2', '1'))
    b.wire(('R1', '2'), ('R2', '1'))
    speed = variant == 'speed'
    low = 39.5 if speed else 36                    # ระดับของเส้น THR ที่คอลัมน์ R–C
    thr = [('U1', '6'), ('U1', '2'), ('C1', '1')]
    more = {}
    if speed:   # Rb = R2 + RV1 แกนกลางต่อปลายล่าง
        b.part('RV1', 'Device:R_Potentiometer', values['RV1'], (50, 37.5), mirror='y')
        b.wire(('R2', '2'), ('RV1', '1'))
        more['N1'] = [('R2', '2'), ('RV1', '1')]
        thr += [('RV1', '3'), ('RV1', '2')]
    else:
        thr.append(('R2', '2'))
    b.part('C1', 'Device:C', values['C1'], (50, low + 3.5))
    b.wire(('RV1', '3') if speed else ('R2', '2'), ('C1', '1'))
    b.wire(('C1', '2'), (50, low + 6))
    b.gnd((50, low + 6))
    b.wire(('U1', '6'), (47, 34), (47, low), (50, low))
    if speed:
        b.wire(('RV1', '2'), (47, 37.5))
    b.label('THR', (47, 36), 180)
    b.wire(('U1', '2'), (31, 30))
    b.label('THR', (31, 30), 180)
    alt = variant == 'alt'
    out = _led_out(b, values, (60, 34) if alt else (56, 30), alt)
    v = _v(spec['supply_v'])
    return b.done({v: [('J1', '1'), ('U1', '8'), ('U1', '4'), ('R1', '1'), *([('R4', '1')] if alt else [])],
                   'GND': [('J1', '2'), ('U1', '1'), ('C2', '2'), ('C1', '2'), ('D1', '1')],
                   'DIS': [('U1', '7'), ('R1', '2'), ('R2', '1')],
                   'THR': thr, 'CV': [('U1', '5'), ('C2', '1')], **more, **out})


def _monostable(b, values, spec, variant):
    _555_core(b, values)
    adjust, button = variant == 'button_adj', variant != 'std'
    col = 53 if adjust else 50
    b.part('R1', 'Device:R_US', values['R1'], (col, 26.5))
    b.wire(('R1', '1'), (col, 24), (40, 24))
    b.part('C1', 'Device:C', values['C1'], (col, 39.5))
    thr, more = [('U1', '7'), ('U1', '6'), ('C1', '1')], {}
    if adjust:   # R = R1 + RV1 แกนกลางต่อปลายล่าง
        b.part('RV1', 'Device:R_Potentiometer', values['RV1'], (col, 30), mirror='y')
        b.wire(('R1', '2'), ('RV1', '1'))
        b.wire(('RV1', '3'), ('C1', '1'))
        b.wire(('RV1', '2'), (col - 2, 30), (col - 2, 32))
        more['N1'] = [('R1', '2'), ('RV1', '1')]
        thr += [('RV1', '3'), ('RV1', '2')]
    else:
        b.wire(('R1', '2'), ('C1', '1'))
        thr.append(('R1', '2'))
    b.wire(('U1', '7'), (col, 32))
    b.wire(('U1', '6'), (col, 34))
    b.wire(('C1', '2'), (col, 42))
    b.gnd((col, 42))
    # ขาเริ่ม (TRIG) ดึงขึ้นด้วย R2 เริ่มนับเมื่อต่อลงกราวด์: จากปุ่ม SW1 หรือสัญญาณที่ J2
    b.part('R2', 'Device:R_US', values['R2'], (31, 27.5), text_left=True)
    b.wire(('R2', '1'), (31, 24.5))
    b.vcc((31, 24.5))
    b.wire(('U1', '2'), (31, 30))
    b.wire(('R2', '2'), (31, 30))
    b.block = 'trig'
    if button:
        b.part('SW1', 'Switch:SW_Push', 'START', (27, 31))
        b.wire(('SW1', '1'), (25, 33))
        b.gnd((25, 33))
        b.link('TRIG', ('trig', ('SW1', '2'), 1), ('core', (31, 30), -1), via=((30, 31), (30, 30)))
        start, ground = ('SW1', '2'), ('SW1', '1')
    else:
        b.part('J2', 'Connector:Screw_Terminal_01x02', 'TRIG_IN', (22, 30), mirror='y')
        b.link('TRIG', ('trig', ('J2', '1'), 1), ('core', (31, 30), -1))
        b.wire(('J2', '2'), (26, 31), (26, 33))
        b.gnd((26, 33))
        start, ground = ('J2', '1'), ('J2', '2')
    b.block = 'core'
    out = _led_out(b, values, (62 if adjust else 56, 30))
    v = _v(spec['supply_v'])
    return b.done({v: [('J1', '1'), ('U1', '8'), ('U1', '4'), ('R1', '1'), ('R2', '1')],
                   'GND': [('J1', '2'), ground, ('U1', '1'), ('C2', '2'), ('C1', '2'), ('D1', '1')],
                   'THR': thr, 'TRIG': [('U1', '2'), ('R2', '2'), start],
                   'CV': [('U1', '5'), ('C2', '1')], **more, **out})


def _pwm(b, values, spec, variant):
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
    b.block = 'out'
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
    motor = variant == 'std'
    b.part('J2', 'Connector:Screw_Terminal_01x02', 'MOTOR' if motor else 'LED_STRIP', (86, 32))
    b.wire(('Q1', '2'), (81, 33), ('J2', '2'))
    if motor:
        b.part('D3', 'Diode:1N5822', values['D3'], (79, 31.5), rot=270, text_left=True)
        b.wire(('D3', '2'), (81, 33))
        b.wire(('D3', '1'), (79, 28))
        b.vcc((79, 28))
        b.wire(('J2', '1'), (82, 32), (82, 29), (79, 29))
    else:
        b.wire(('J2', '1'), (82, 32), (82, 29))
        b.vcc((82, 29))
    b.block = 'core'
    clamp = lambda n: [('D3', n)] if motor else []
    v = _v(spec['supply_v'])
    return b.done({v: [('J1', '1'), ('U1', '8'), ('U1', '4'), ('R1', '1'), *clamp('1'), ('J2', '1')],
                   'GND': [('J1', '2'), ('U1', '1'), ('C2', '2'), ('C1', '2'), ('R3', '2'), ('Q1', '3')],
                   'DIS': [('U1', '7'), ('R1', '2'), ('D2', '1'), ('D1', '2')],
                   'N1': [('D1', '1'), ('RV1', '3')], 'N2': [('D2', '2'), ('RV1', '1')],
                   'THR': [('U1', '6'), ('U1', '2'), ('RV1', '2'), ('C1', '1')],
                   'CV': [('U1', '5'), ('C2', '1')], 'OUT': [('U1', '3'), ('R2', '1')],
                   'GATE': [('R2', '2'), ('Q1', '1'), ('R3', '1')],
                   'DRAIN': [('Q1', '2'), *clamp('2'), ('J2', '2')]})


def _lm317(b, values, spec, variant):
    vin = _v(spec['vin_v'])
    protect = variant == 'protect'
    ox = 58 if protect else 54                     # คอลัมน์ของ C2
    b.block = 'in'
    b.part('J1', 'Connector:Screw_Terminal_01x02', 'PWR_IN', (20, 30), mirror='y')
    b.block = 'core'
    b.part('U1', 'Regulator_Linear:LM317_TO-220', 'LM317', (40, 30))
    b.part('C1', 'Device:C', values['C1'], (30, 32.5))
    b.link(vin, ('in', ('J1', '1'), 1), ('core', (30, 30), -1))
    b.wire((30, 30), ('U1', '3'))
    b.wire((30, 30), ('C1', '1'))
    b.wire(('C1', '2'), (30, 35))
    b.gnd((30, 35))
    b.block = 'in'
    b.wire(('J1', '2'), (24, 31), (24, 35))
    b.gnd((24, 35))
    b.block = 'core'
    b.part('R1', 'Device:R_US', values['R1'], (48, 31.5))
    b.part('C2', 'Device:C', values['C2'], (ox, 32.5))
    b.block = 'out'
    b.part('J2', 'Connector:Screw_Terminal_01x02', 'PWR_OUT', (ox + 8, 30))
    b.block = 'core'
    b.wire(('U1', '2'), ('R1', '1'))
    b.wire(('R1', '1'), (ox, 30))
    b.link('VOUT', ('core', (ox, 30), 1), ('out', ('J2', '1'), -1))
    b.wire((ox, 30), ('C2', '1'))
    b.wire(('C2', '2'), (ox, 35))
    b.gnd((ox, 35))
    b.block = 'out'
    b.wire(('J2', '2'), (ox + 4, 31), (ox + 4, 34))
    b.gnd((ox + 4, 34))
    b.block = 'core'
    b.wire(('U1', '1'), (44, 33))
    b.wire((44, 33), ('R1', '2'))
    nets = {vin: [('J1', '1'), ('C1', '1'), ('U1', '3')],
            'GND': [('J1', '2'), ('C1', '2'), ('C2', '2'), ('J2', '2')],
            'VOUT': [('U1', '2'), ('R1', '1'), ('C2', '1'), ('J2', '1')],
            'ADJ': [('U1', '1'), ('R1', '2')]}
    if protect:   # D1: OUT → IN, D2: ADJ → OUT, C3 กรองที่ขา ADJ
        b.part('D1', 'Diode:1N4007', values['D1'], (40, 25))
        b.wire(('D1', '1'), (35, 25), (35, 30))
        b.wire(('D1', '2'), (45, 25), (45, 30))
        b.part('D2', 'Diode:1N4007', values['D2'], (52, 31.5), rot=270)
        b.wire(('R1', '2'), ('D2', '2'))
        b.part('C3', 'Device:C_Polarized', values['C3'], (52, 35.5))
        b.wire(('D2', '2'), ('C3', '1'))
        b.wire(('C3', '2'), (52, 38))
        b.gnd((52, 38))
        nets[vin].append(('D1', '1'))
        nets['VOUT'] += [('D1', '2'), ('D2', '1')]
        nets['ADJ'] += [('D2', '2'), ('C3', '1')]
        nets['GND'].append(('C3', '2'))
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
    return b.done(nets)


def _lm78(b, values, spec, variant):
    """LM78xx: รับไฟ DC จาก J1 หรือ (ac78xx) ไฟ AC จากหม้อแปลงผ่านบริดจ์กับ C กรอง"""
    ac = variant == 'ac78xx'
    y = 32 if ac else 30
    raw = 'VRAW' if ac else _v(spec['vin_v'])
    small = 'C3' if ac else 'C1'                   # C ตัวเล็กชิดขาเข้า IC
    b.block = 'in'
    nets = {raw: [('U1', '1'), (small, '1')], 'GND': [('U1', '2'), (small, '2'), ('C2', '2'), ('J2', '2')],
            'VOUT': [('U1', '3'), ('C2', '1'), ('J2', '1')]}
    if ac:
        b.part('J1', 'Connector:Screw_Terminal_01x02', 'AC_IN', (14, 31), mirror='y')
        b.part('BR1', 'Diode_Bridge:KBU6A', values['BR1'], (24, 32))
        b.wire(('J1', '1'), (18, 31), (18, 28), (24, 28), ('BR1', '3'))
        b.wire(('J1', '2'), (17, 32), (17, 38), (24, 38), ('BR1', '2'))
        b.wire(('BR1', '4'), (20, 32), (20, 34))
        b.gnd((20, 34))
        b.part('C1', 'Device:C_Polarized', values['C1'], (31, 33.5))
        b.wire(('BR1', '1'), ('C1', '1'))
        b.wire(('C1', '2'), (31, 36))
        b.gnd((31, 36))
        start = ('C1', '1')
        nets.update({'AC1': [('J1', '1'), ('BR1', '3')], 'AC2': [('J1', '2'), ('BR1', '2')]})
        nets[raw] += [('BR1', '1'), ('C1', '1')]
        nets['GND'] += [('BR1', '4'), ('C1', '2')]
    else:
        b.part('J1', 'Connector:Screw_Terminal_01x02', 'PWR_IN', (24, 30), mirror='y')
        b.wire(('J1', '2'), (28, 31), (28, 35))
        b.gnd((28, 35))
        start = ('J1', '1')
        nets[raw].append(('J1', '1'))
        nets['GND'].append(('J1', '2'))
    b.block = 'core'
    b.part('U1', 'Regulator_Linear:LM78xx_TO-220', values['U1'], (45, y))
    b.part(small, 'Device:C', values[small], (37, y + 2.5))
    b.link(raw, ('in', start, 1), ('core', (37, y), -1))
    b.wire((37, y), ('U1', '1'))
    b.wire((37, y), (small, '1'))
    b.wire((small, '2'), (37, y + 5))
    b.gnd((37, y + 5))
    b.wire(('U1', '2'), (45, y + 5))
    b.gnd((45, y + 5))
    b.part('C2', 'Device:C', values['C2'], (52, y + 2.5))
    b.wire(('U1', '3'), (52, y))
    b.wire((52, y), ('C2', '1'))
    b.wire(('C2', '2'), (52, y + 5))
    b.gnd((52, y + 5))
    b.block = 'out'
    b.part('J2', 'Connector:Screw_Terminal_01x02', 'PWR_OUT', (61, y))
    b.link('VOUT', ('core', (52, y), 1), ('out', ('J2', '1'), -1))
    b.wire(('J2', '2'), (57, y + 1), (57, y + 4))
    b.gnd((57, y + 4))
    return b.done(nets)


def _opamp(b, values, spec, variant):
    v = _v(spec['supply_v'])
    b.power_in()
    b.part('U1', 'Amplifier_Operational:LM358', 'LM358', (45, 30), unit=1)
    b.block = 'sup'
    b.part('U1', 'Amplifier_Operational:LM358', 'LM358', (30, 42), unit=3)
    b.wire(('U1', '8'), (29, 37))
    b.vcc((29, 37))
    b.wire(('U1', '4'), (29, 47))
    b.gnd((29, 47))
    b.part('C1', 'Device:C', values['C1'], (37, 42))
    b.wire(('C1', '1'), (37, 38), (29, 38))
    b.wire(('C1', '2'), (37, 45))
    b.gnd((37, 45))
    b.block = 'sig'
    b.part('J2', 'Connector:Screw_Terminal_01x02', 'SIG_IN', (28, 29), mirror='y')
    b.link('IN', ('sig', ('J2', '1'), 1), ('core', ('U1', '3'), -1))
    b.wire(('J2', '2'), (32, 30), (32, 32))
    b.gnd((32, 32))
    buffered = variant == 'buffer'
    b.block = 'out'
    b.part('J3', 'Connector:Screw_Terminal_01x02', 'SIG_OUT', (76, 31) if buffered else (60, 30))
    x, y = (73, 32) if buffered else (57, 31)
    b.block = 'core'
    b.wire(('U1', '1'), (52, 30))
    nets = {v: [('J1', '1'), ('U1', '8'), ('C1', '1')],
            'GND': [('J1', '2'), ('U1', '4'), ('C1', '2'), ('J2', '2'), ('J3', '2')],
            'IN': [('J2', '1'), ('U1', '3')], 'FB': [('U1', '2')], 'OUT': [('U1', '1')]}
    if buffered:   # ชุด B ของชิปเดิม ต่อขาออกเข้าขาลบตรง ๆ
        b.block = 'buf'
        b.part('U1', 'Amplifier_Operational:LM358', 'LM358', (62, 31), unit=2)
        b.link('OUT', ('core', (52, 30), 1), ('buf', ('U1', '5'), -1))
        b.wire(('U1', '7'), (67, 31))
        b.wire(('U1', '6'), (58, 32), (58, 36), (67, 36), (67, 31))
        b.link('OUT2', ('buf', (67, 31), 1), ('out', ('J3', '1'), -1))
        nets['OUT'].append(('U1', '5'))
        nets['OUT2'] = [('U1', '7'), ('U1', '6'), ('J3', '1')]
    else:
        b.link('OUT', ('core', (52, 30), 1), ('out', ('J3', '1'), -1))
        nets['OUT'].append(('J3', '1'))
    b.block = 'out'
    b.wire(('J3', '2'), (x, y), (x, y + 2))
    b.gnd((x, y + 2))
    b.block = 'core'
    if 'R1' not in values:   # บัฟเฟอร์: ขาออกต่อขาลบตรง ๆ
        b.wire(('U1', '2'), (41, 31), (41, 35), (52, 35), (52, 30))
        nets['OUT'] += nets.pop('FB')
        return b.done(nets)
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
    return b.done(nets)


def _led(b, values, spec, variant):
    v = _v(spec['supply_v'])
    b.block = 'in'
    b.part('J1', 'Connector:Screw_Terminal_01x02', 'PWR_IN', (20, 30), mirror='y')
    b.wire(('J1', '2'), (24, 31), (24, 33))
    b.gnd((24, 33))
    nets = {v: [('J1', '1')], 'GND': [('J1', '2')]}
    start, shift = ('J1', '1'), 0
    if variant == 'button':
        b.part('SW1', 'Switch:SW_Push', 'ON', (28, 30))
        b.wire(('J1', '1'), ('SW1', '1'))
        nets = {v: [('SW1', '2')], 'VIN': [('J1', '1'), ('SW1', '1')], 'GND': [('J1', '2')]}
        start, shift = ('SW1', '2'), 8
    b.block = 'core'
    if variant == 'triple':   # สามแขนงห้อยจากรางไฟ แต่ละดวงมีตัวต้านทานของตัวเอง
        xs = (30, 38, 46)
        for k, x in enumerate(xs, 1):
            b.part(f'R{k}', 'Device:R_US', values[f'R{k}'], (x, 32.5))
            b.part(f'D{k}', 'Device:LED', values[f'D{k}'], (x, 37), rot=90)
        b.link(v, ('in', start, 1), ('core', (xs[0], 30), -1))
        b.wire(*((x, 30) for x in xs))
        for k, x in enumerate(xs, 1):
            b.wire((x, 30), (f'R{k}', '1'))
            b.wire((f'R{k}', '2'), (f'D{k}', '2'))
            b.wire((f'D{k}', '1'), (x, 39.5))
            b.gnd((x, 39.5))
            nets[v].append((f'R{k}', '1'))
            nets[f'LED{k}'] = [(f'R{k}', '2'), (f'D{k}', '2')]
            nets['GND'].append((f'D{k}', '1'))
        return b.done(nets)
    b.part('R1', 'Device:R_US', values['R1'], (27.5 + shift, 30), rot=90)
    b.part('D1', 'Device:LED', values['D1'], (32 + shift, 33), rot=90)
    b.link(v, ('in', start, 1), ('core', ('R1', '1'), -1))
    b.wire(('R1', '2'), (32 + shift, 30), ('D1', '2'))
    b.wire(('D1', '1'), (32 + shift, 36))
    b.gnd((32 + shift, 36))
    nets[v].append(('R1', '1'))
    nets['GND'].append(('D1', '1'))
    nets['LED'] = [('R1', '2'), ('D1', '2')]
    return b.done(nets)


BUILD = {'555_astable': _astable, '555_monostable': _monostable, '555_pwm': _pwm,
         'lm317': _lm317, 'opamp_noninv': _opamp, 'led': _led}


def template(circuit, picked, spec, variant='std', layout=0):
    from .layout import arrange
    from .variants import VARIANTS
    draw = _lm78 if variant in ('78xx', 'ac78xx') else BUILD[circuit]
    b = _B(circuit, _v(spec.get('supply_v') or spec.get('vin_v') or 0), split=layout > 0)
    t = draw(b, dict(picked.values), spec, variant)
    _, t.title, t.title_en = VARIANTS[circuit][variant]
    return arrange(t, layout) if layout else t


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
