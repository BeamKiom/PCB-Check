"""สร้างวงจรสังเคราะห์จากอุปกรณ์ที่นักศึกษาใช้บ่อย รู้เฉลยแน่นอนเพราะเป็นคนต่อเอง

make_board(rng) คืน [(ชื่อเส้นตามหน้าที่, [(ref, ขา, value)], role)]
"""
from collections import defaultdict


class Circuit:
    def __init__(self, rng):
        self.rng, self.count = rng, defaultdict(int)
        self.nets, self.roles = defaultdict(list), {}

    def part(self, prefix, value, **pins):
        """pins: p1='เส้น' หรือ p2_5='เส้น' สำหรับหลายขา"""
        self.count[prefix] += 1
        ref = f'{prefix}{self.count[prefix]}'
        for key, net in pins.items():
            for number in key[1:].split('_'):
                self.nets[net].append((ref, number, value))
        return ref

    def role(self, role, *names):
        for n in names:
            self.roles[n] = role

    def cap(self, net, big=False):
        values = ['10uF', '47uF', '100uF/25V', '220uF', '470uF', '1000uF'] if big else ['100nF', '0.1uF', '1uF', '22uF']
        self.part('C', self.rng.choice(values), p1=net, p2='GND')

    def res(self, a, b, *values):
        self.part('R', self.rng.choice(values or ('10k', '4.7k', '1k')), p1=a, p2=b)


def _source(c):
    r = c.rng
    kind = r.choice(['jack', 'terminal', 'usb', 'battery', 'ac'])
    if kind == 'usb':
        rail = r.choice(['VBUS', '+5V', 'VUSB', '5V'])
        if r.random() < .5:
            c.part('USB', r.choice(['TYPE-C-31-M-12', 'USB-C 16P']), pA4_B9=rail, pA1_B12='GND', pA5='CC1', pB5='CC2', pA6='USB_DP', pA7='USB_DM')
            c.res('CC1', 'GND', '5.1k'); c.res('CC2', 'GND', '5.1k')
            c.role('signal', 'CC1', 'CC2')
        else:
            c.part('USB', 'Micro-USB', p1=rail, p2='USB_DM', p3='USB_DP', p5='GND')
        c.usb, volts = True, 5
    elif kind == 'battery':
        rail, volts = r.choice(['VBAT', '+BATT', 'BAT+', 'B+']), r.choice([3.7, 7.4, 11.1])
        c.part(r.choice(['BT', 'J']), r.choice(['18650', 'XT60', 'JST-PH-2P', 'LiPo']), p1=rail, p2='GND')
    elif kind == 'ac':
        rail, volts = r.choice(['V_RAW', '+VIN', 'VDC', 'VIN']), r.choice([12, 18, 24])
        c.part('J', r.choice(['KF301-2P', 'AC IN']), p1='AC1', p2='AC2')
        c.part(r.choice(['D', 'BR', 'U']), r.choice(['KBP307', 'DB107', 'KBU810']), p1=rail, p2='AC1', p3='AC2', p4='GND')
        c.cap(rail, True)
        c.role('power', 'AC1', 'AC2')
    else:
        rail, volts = r.choice(['VIN', '+12V', '12V', 'VCC_IN', '+24V', 'DC_IN', 'VM']), r.choice([9, 12, 24])
        c.part(r.choice(['J', 'P', 'U', 'CN']), 'DC-005' if kind == 'jack' else r.choice(['KF301-2P', 'WJ2EDG-5.08-2P', 'XH-2A']), p1=rail, p2='GND')
        if r.random() < .5:
            inner = r.choice(['VIN_P', 'VIN_F', 'V_PROT', 'VSYS'])
            c.part(*r.choice([('D', 'SS34'), ('F', '2A Fuse'), ('D', '1N5822')]), p1=inner, p2=rail)
            c.role('power', inner)
            c.role('power', rail)
            rail = inner
    c.role('power', rail)
    c.cap(rail, True)
    return rail, volts


def _regulator(c, rail, volts):
    """คืนชื่อรางไฟโลจิก"""
    r = c.rng
    out = r.choice(['+3V3', '3V3', '3.3V', 'VCC_3V3', 'VDD'] + (['+5V', '5V', 'VCC', '5V_SYS'] if volts > 5 else []))
    three = '3' in out or out == 'VDD'
    if volts <= 5:
        kind = 'ldo'
    else:
        kind = r.choice(['7805', 'ldo', 'lm317', 'lm2596', 'mp1584', 'xl4015'])
    if kind == '7805':
        c.part('U', 'L78L33' if three else r.choice(['L7805CV', 'LM7805', '7805']), p1=rail, p2='GND', p3=out)
    elif kind == 'ldo':
        c.part('U', r.choice(['AMS1117-3.3', 'LM1117-3.3']) if three else 'AMS1117-5.0', p1='GND', p2_4=out, p3=rail)
    elif kind == 'lm317':
        c.part('U', r.choice(['LM317T', 'LM317']), p1='ADJ', p2=out, p3=rail)
        c.res(out, 'ADJ', '240'); c.res('ADJ', 'GND', '720', '5k')
        c.role('signal', 'ADJ')
    else:
        sw, fb = r.choice(['SW', 'LX', 'SW_NODE', 'VSW']), r.choice(['FB', 'VFB'])
        if kind == 'lm2596':
            c.part('U', r.choice(['LM2596S-ADJ', 'LM2596S-5.0', 'XL2596S-ADJ']), p1=rail, p2=sw, p3_5='GND', p4=fb)
        elif kind == 'mp1584':
            c.part('U', 'MP1584EN', p1=sw, p2='EN_BUCK', p3='COMP', p4=fb, p5='GND', p7=rail, p8='BST')
            c.res(rail, 'EN_BUCK', '100k'); c.part('C', '10nF', p1='BST', p2=sw); c.part('C', '150pF', p1='COMP', p2='GND')
            c.role('signal', 'EN_BUCK', 'COMP', 'BST')
        else:
            c.part('U', 'XL4015E1', p1='GND', p2=fb, p3=sw, p4='VC', p5=rail)
            c.part('C', '1uF', p1=rail, p2='VC')
            c.role('signal', 'VC')
        c.part('L', r.choice(['33uH', '47uH', '10uH', '22uH']), p1=sw, p2=out)
        c.part('D', r.choice(['SS34', 'SS54', '1N5822']), p1=sw, p2='GND')
        c.res(out, fb, '3.1k', '40.2k'); c.res(fb, 'GND', '1k', '7.68k')
        c.role('power', sw); c.role('signal', fb)
    c.role('power', out)
    c.cap(out); c.cap(out, True)
    return out


def _mcu(c, vcc):
    """คืนรายชื่อขา GPIO ที่ยังว่าง เป็น callable ต่อกับเส้น"""
    r = c.rng
    kind = r.choice(['esp32', 'stm32'] if '3' in vcc or vcc == 'VDD' else ['atmega', 'none'])
    if kind == 'none':
        ref = c.part('U', r.choice(['Arduino Nano', 'ESP32-DEVKIT-30P', 'RPi Pico']), p1='GND')
        c.nets[vcc].append((ref, '2', c.nets['GND'][-1][2]))
        free, rst, sda, scl, tx, rx = [str(i) for i in range(5, 24)], None, '24', '25', '26', '27'
        value = c.nets['GND'][-1][2]
    elif kind == 'atmega':
        value = r.choice(['ATMEGA328P-PU', 'ATmega328P'])
        ref = c.part('U', value, p1='RESET', p7_20=vcc, p8_22='GND', p9='XTAL1', p10='XTAL2')
        free, rst, sda, scl, tx, rx = '4 5 6 11 12 13 14 15 16 23 24 25'.split(), 'RESET', '27', '28', '3', '2'
    elif kind == 'esp32':
        value = r.choice(['ESP32-WROOM-32', 'ESP32-WROOM-32E'])
        ref = c.part('U', value, p1_15_38_39='GND', p2=vcc, p3='EN', p25='IO0')
        c.res(vcc, 'IO0', '10k'); c.part('SW', 'TACT-6x6', p1='IO0', p2='GND'); c.role('signal', 'IO0')
        free, rst, sda, scl, tx, rx = '8 9 10 11 12 13 14 16 23 24 26 27 28 29 30 31 37'.split(), 'EN', '33', '36', '35', '34'
    else:
        value = 'STM32F103C8T6'
        ref = c.part('U', value, p1_9_24_36_48=vcc, p8_23_35_47='GND', p7='NRST', p5='OSC_IN', p6='OSC_OUT', p44='BOOT0', p34='SWDIO', p37='SWCLK')
        c.res('BOOT0', 'GND', '10k'); c.part('J', 'SWD 4P', p1=vcc, p2='SWDIO', p3='SWCLK', p4='GND')
        c.role('signal', 'BOOT0', 'SWDIO', 'SWCLK')
        free, rst, sda, scl, tx, rx = '10 11 12 13 14 15 16 17 18 19 25 26 27 28 29'.split(), 'NRST', '43', '42', '30', '31'
    if rst:
        c.res(vcc, rst, '10k'); c.part('SW', r.choice(['TACT-6x6', 'SKRPACE010']), p1=rst, p2='GND'); c.role('signal', rst)
    for a, b in (('XTAL1', 'XTAL2'), ('OSC_IN', 'OSC_OUT')):
        if a in c.nets:
            c.part('X', r.choice(['16MHz', '8MHz']), p1=a, p2=b)
            for n in (a, b):
                c.part('C', r.choice(['22pF', '18pF']), p1=n, p2='GND')
            c.role('signal', a, b)
    c.cap(vcc)
    r.shuffle(free)

    def wire(net, number=None):
        if number or free:
            c.nets[net].append((ref, number or free.pop(), value))
        c.role('signal', net)
    return wire, dict(sda=sda, scl=scl, tx=tx, rx=rx)


def _i2c(c, vcc, wire, pin):
    r = c.rng
    tag = r.choice(['', '', '_3V3', '1'])  # ชื่อหลอกที่มีคำว่า 3V3
    sda, scl = 'SDA' + tag, 'SCL' + tag
    wire(sda, pin['sda']); wire(scl, pin['scl'])
    c.res(vcc, sda); c.res(vcc, scl)
    if r.random() < .6:
        c.part('U', 'MPU6050', p8_13=vcc, p18='GND', p23=scl, p24=sda, p12='MPU_INT'); wire('MPU_INT')
    if r.random() < .6:
        c.part(r.choice(['J', 'OLED', 'U']), r.choice(['SSD1306 OLED', 'PH-4P', 'HDR-1x4']), p1='GND', p2=vcc, p3=scl, p4=sda)


def _uart(c, vcc, wire, pin):
    tx, rx = c.rng.choice([('TXD', 'RXD'), ('TX', 'RX'), ('UART_TX', 'UART_RX')])
    wire(tx, pin['tx']); wire(rx, pin['rx'])
    if getattr(c, 'usb', False):
        c.part('U', 'CH340C', p1='GND', p2=rx, p3=tx, p5='USB_DP', p6='USB_DM', p16=vcc)
        c.role('signal', 'USB_DP', 'USB_DM')
    else:
        c.part('J', 'HDR-1x4', p1=vcc, p2=tx, p3=rx, p4='GND')


def _leds(c, vcc, wire, _):
    for i in range(1, c.rng.randint(2, 4)):
        net, k = f'LED{i}', f'LED{i}_A'
        wire(net); c.res(net, k, '330', '1k', '220')
        c.part('D', c.rng.choice(['LED-RED', 'LED 0805', 'LED-GREEN']), p1='GND', p2=k); c.role('signal', k)
    if c.rng.random() < .6:  # ไฟแสดงสถานะ ชื่อมีคำว่า PWR แต่กินกระแสไม่กี่ mA
        c.res(vcc, 'PWR_LED', '1k'); c.part('D', 'LED-GREEN', p1='GND', p2='PWR_LED'); c.role('signal', 'PWR_LED')


def _sense(c, rail, wire, _):
    net = c.rng.choice(['VBAT_SENSE', 'VIN_ADC', 'ADC_VIN', 'V_MON'])
    c.res(rail, net, '100k', '47k', '30k'); c.res(net, 'GND', '10k', '7.5k'); c.part('C', '100nF', p1=net, p2='GND')
    wire(net)


def _relay(c, rail, wire, _):
    r = c.rng
    ctl, base, coil = r.choice(['RELAY', 'RLY_IN', 'RELAY_CTRL']), 'RLY_B', 'RLY_COIL'
    wire(ctl); c.res(ctl, base, '1k', '2.2k')
    c.part('Q', r.choice(['2N2222', 'S8050', 'BC547']), p1='GND', p2=base, p3=coil)
    c.part('D', r.choice(['1N4148', '1N4007']), p1=rail, p2=coil)
    c.part(r.choice(['K', 'RLY']), r.choice(['SRD-05VDC-SL-C', 'SRD-12VDC-SL-C']), p1=rail, p2=coil, p3='COM', p4='NO', p5='NC')
    c.part('J', 'KF301-3P', p1='NO', p2='COM', p3='NC')
    c.role('signal', base); c.role('power', coil, 'COM', 'NO', 'NC')


def _motor(c, rail, vcc, wire):
    r, outs = c.rng, [r_ for r_ in (('OUT1', 'OUT2', 'OUT3', 'OUT4'), ('MA+', 'MA-', 'MB+', 'MB-'), ('AO1', 'AO2', 'BO1', 'BO2'))]
    a, b, d, e = r.choice(outs)
    ins = r.choice([('IN1', 'IN2', 'IN3', 'IN4'), ('AIN1', 'AIN2', 'BIN1', 'BIN2'), ('PWM_A1', 'PWM_A2', 'PWM_B1', 'PWM_B2')])
    if r.random() < .5:
        c.part('U', 'L298N', p2=a, p3=b, p4=rail, p5=ins[0], p6_11=vcc, p7=ins[1], p1_8_15='GND', p9=vcc, p10=ins[2], p12=ins[3], p13=d, p14=e)
    else:
        c.part('U', 'DRV8833PWP', p1='nSLEEP', p2=a, p3_6_13='GND', p4=b, p5=e, p7=d, p9=ins[2], p10=ins[3], p11='VCP', p12=rail, p14='VINT', p15=ins[1], p16=ins[0])
        wire('nSLEEP'); c.part('C', '10nF', p1='VCP', p2=rail); c.part('C', '2.2uF', p1='VINT', p2='GND')
    for n in ins:
        wire(n)
    c.part('J', r.choice(['KF301-2P', 'XH-2A']), p1=a, p2=b); c.part('J', r.choice(['KF301-2P', 'XH-2A']), p1=d, p2=e)
    c.role('power', a, b, d, e)


def _mosfet(c, rail, wire, _):
    r = c.rng
    ctl, gate, load = r.choice(['PWM', 'FAN_PWM', 'HEATER_EN', 'PWR_EN']), 'GATE', r.choice(['LOAD-', 'FAN-', 'HEATER-'])
    wire(ctl); c.res(ctl, gate, '100', '220'); c.res(gate, 'GND', '10k')
    c.part('Q', r.choice(['IRLZ44N', 'IRF540N']), p1=gate, p2=load, p3='GND')
    c.part('J', 'KF301-2P', p1=rail, p2=load)
    c.role('signal', gate); c.role('power', load)


def _analog(c, vcc, wire, _):
    r = c.rng
    if r.random() < .5:
        c.part('U', r.choice(['LM358', 'LM358P']), p1='AMP_OUT', p2='AMP_N', p3='AIN', p4='GND', p8=vcc)
        c.res('AMP_OUT', 'AMP_N', '10k', '100k'); c.res('AMP_N', 'GND'); c.part('J', 'XH-3A', p1=vcc, p2='AIN', p3='GND')
        wire('AMP_OUT'); c.role('signal', 'AMP_N', 'AIN')
    else:
        c.part('U', 'NE555P', p1='GND', p2_6='TRIG', p3='555_OUT', p4_8=vcc, p5='CV', p7='DIS')
        c.res(vcc, 'DIS'); c.res('DIS', 'TRIG'); c.part('C', '10uF', p1='TRIG', p2='GND'); c.part('C', '10nF', p1='CV', p2='GND')
        wire('555_OUT'); c.role('signal', 'TRIG', 'CV', 'DIS')


def make_board(rng):
    c = Circuit(rng)
    c.role('ground', 'GND')
    rail, volts = _source(c)
    vcc = _regulator(c, rail, volts)
    wire, pin = _mcu(c, vcc)
    blocks = [lambda: _i2c(c, vcc, wire, pin), lambda: _uart(c, vcc, wire, pin), lambda: _leds(c, vcc, wire, pin),
              lambda: _sense(c, rail, wire, pin), lambda: _relay(c, rail, wire, pin), lambda: _motor(c, rail, vcc, wire),
              lambda: _mosfet(c, rail, wire, pin), lambda: _analog(c, vcc, wire, pin)]
    for block in rng.sample(blocks, rng.randint(2, 5)):
        block()
    ground = rng.choice(['GND', 'GND', 'GND', 'PGND', 'AGND', 'VSS', '0V'])
    return [(ground if n == 'GND' else n, pins, c.roles[n]) for n, pins in c.nets.items()
            if n in c.roles and len(pins) > 1]
