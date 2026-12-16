"""บอร์ดสังเคราะห์สำหรับงาน circuit: ภาคจ่ายไฟ + MCU จาก synth.py แล้วสุ่มวงจรที่นักศึกษาทำบ่อยเพิ่ม
ชื่อรุ่นของ IC ในที่นี้เป็นตัวแทนตระกูลเท่านั้น dataset/circuits.py สุ่มชื่อรุ่นใหม่ตามชุด train/test อีกที

make_circuit_board(rng) คืน [(ชื่อเส้น, [(ref, ขา, value)], role)] แบบเดียวกับ synth.make_board
"""
from dataset.synth import Circuit, _analog, _i2c, _leds, _mcu, _motor, _regulator, _source, _uart

UNKNOWN_PREFIX = ('QX', 'HZ', 'ZT', 'KMQ', 'PLX', 'YJ', 'WQ', 'GXZ')


def _charger(c, rail, vcc, wire):
    c.part('U', 'TP4056', p1='GND', p2='PROG', p3='GND', p4=rail, p5='VBAT', p6='STDBY', p7='CHRG', p8=rail)
    c.res('PROG', 'GND', '1.2k', '2k', '3k')
    for n in ('CHRG', 'STDBY'):
        c.res(rail, n + '_LED', '1k'); c.part('D', 'LED-RED', p1=n, p2=n + '_LED')
    c.part('BT', '18650', p1='VBAT', p2='GND'); c.cap('VBAT')
    c.role('power', 'VBAT'); c.role('signal', 'PROG', 'CHRG', 'STDBY', 'CHRG_LED', 'STDBY_LED')


def _boost(c, rail, vcc, wire):
    out = c.rng.choice(['+12V', 'V_BOOST', '+5V_BOOST', 'VOUT'])
    c.part('U', 'MT3608', p1='SW_B', p2='GND', p3='FB_B', p4='EN_B', p5=rail)
    c.res(rail, 'EN_B', '100k')
    c.part('L', c.rng.choice(['22uH', '4.7uH']), p1=rail, p2='SW_B'); c.part('D', 'SS34', p1='SW_B', p2=out)
    c.res(out, 'FB_B', '22k', '56k'); c.res('FB_B', 'GND', '2.2k', '3k')
    c.cap(out, True)
    c.role('power', out, 'SW_B'); c.role('signal', 'FB_B', 'EN_B')


def _timer(c, rail, vcc, wire):
    if c.rng.random() < .6:  # astable
        c.part('U', 'NE555', p1='GND', p2_6='THR', p3='OSC_OUT', p4_8=vcc, p5='CV', p7='DIS')
        c.res(vcc, 'DIS', '1k', '4.7k'); c.res('DIS', 'THR', '10k', '47k', '7.5k')
        c.part('C', c.rng.choice(['1nF', '10nF', '100nF', '10uF']), p1='THR', p2='GND')
        c.role('signal', 'THR', 'DIS')
    else:  # monostable
        c.part('U', 'NE555', p1='GND', p2='TRIG', p3='OSC_OUT', p4_8=vcc, p5='CV', p6_7='TD')
        c.res(vcc, 'TD', '100k', '470k'); c.part('C', c.rng.choice(['10uF', '47uF']), p1='TD', p2='GND')
        c.res(vcc, 'TRIG', '10k'); c.part('SW', 'TACT-6x6', p1='TRIG', p2='GND')
        c.role('signal', 'TRIG', 'TD')
    c.part('C', '10nF', p1='CV', p2='GND')
    c.res('OSC_OUT', 'OUT_LED', '330'); c.part('D', 'LED-RED', p1='GND', p2='OUT_LED')
    c.role('signal', 'CV', 'OSC_OUT', 'OUT_LED')


def _rs485(c, rail, vcc, wire):
    c.part('U', 'MAX485', p1='RO', p2_3='DE', p4='DI', p5='GND', p6='RS485_A', p7='RS485_B', p8=vcc)
    for n in ('RO', 'DE', 'DI'):
        wire(n)
    c.res('RS485_A', 'RS485_B', '120'); c.part('J', 'KF301-3P', p1='RS485_A', p2='RS485_B', p3='GND')
    c.role('signal', 'RS485_A', 'RS485_B')


def _sensor(c, rail, vcc, wire):
    c.part('U', c.rng.choice(['BME280', 'SHT30-DIS', 'AHT21']), p1='GND', p2=vcc, p3='SCL_S', p4='SDA_S')
    wire('SCL_S'); wire('SDA_S'); c.res(vcc, 'SCL_S', '4.7k'); c.res(vcc, 'SDA_S', '4.7k'); c.cap(vcc)


def _shift(c, rail, vcc, wire):
    c.part('U', '74HC595', p8='GND', p16_10=vcc, p14='SER', p11='SRCLK', p12='RCLK', p13='GND',
           p15='Q0', p1='Q1', p2='Q2', p3='Q3')
    for n in ('SER', 'SRCLK', 'RCLK'):
        wire(n)
    for q in ('Q0', 'Q1', 'Q2', 'Q3'):
        c.res(q, q + '_L', '330'); c.part('D', 'LED-GREEN', p1='GND', p2=q + '_L'); c.role('signal', q, q + '_L')
    c.cap(vcc)


def _led_driver(c, rail, vcc, wire):
    c.part('U', 'MAX7219CNG', p4_9='GND', p19=vcc, p1='DIN', p12='LOAD', p13='CLK', p18='ISET',
           p2='DIG0', p11='DIG1', p14='SEGA', p16='SEGB')
    for n in ('DIN', 'LOAD', 'CLK'):
        wire(n)
    c.res(vcc, 'ISET', '10k')
    c.part('DS', '7SEG-4DIGIT', p1='DIG0', p2='DIG1', p3='SEGA', p4='SEGB')
    c.role('signal', 'ISET', 'DIG0', 'DIG1', 'SEGA', 'SEGB')


def _unknown(c, rail, vcc, wire):
    r = c.rng
    value = f'{r.choice(UNKNOWN_PREFIX)}{r.randint(100, 9999)}{r.choice(["", "A", "-T", "B1"])}'
    tag = r.randint(1, 99)
    pins = {'p1': 'GND', f'p{r.randint(2, 4)}': vcc}
    for i in range(r.randint(1, 4)):
        pins[f'p{5 + i}'] = f'X{tag}_{i}'
        c.role('signal', f'X{tag}_{i}')
    c.part('U', value, **pins)
    for n in list(pins.values())[2:]:
        if r.random() < .5:
            wire(n)
        else:
            c.res(n, 'GND', '10k')


BLOCKS = [_charger, _boost, _timer, _rs485, _sensor, _shift, _led_driver]


def make_circuit_board(rng):
    c = Circuit(rng)
    c.role('ground', 'GND')
    rail, volts = _source(c)
    vcc = _regulator(c, rail, volts)
    wire, pin = _mcu(c, vcc)
    old = [lambda: _i2c(c, vcc, wire, pin), lambda: _uart(c, vcc, wire, pin), lambda: _leds(c, vcc, wire, pin),
           lambda: _motor(c, rail, vcc, wire), lambda: _analog(c, vcc, wire, pin)]
    new = [lambda b=b: b(c, rail, vcc, wire) for b in BLOCKS]
    for block in rng.sample(old, rng.randint(0, 2)) + rng.sample(new, rng.randint(1, 3)):
        block()
    for _ in range(rng.choice([0, 0, 1, 1, 1, 2])):
        _unknown(c, rail, vcc, wire)
    return [(n, pins, c.roles.get(n, 'signal')) for n, pins in c.nets.items() if len(pins) > 1]
