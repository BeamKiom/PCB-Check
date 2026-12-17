"""สเปกตัวอย่างที่ใช้ร่วมกันในชุดทดสอบส่วนออกแบบวงจร"""
from pcb_checker.design.spec import check_spec
from pcb_checker.design.templates import template
from pcb_checker.design.values import pick

ALL = ['555_astable', '555_monostable', '555_pwm', 'lm317', 'opamp_noninv', 'led']
SPECS = {'555_astable': {'freq_hz': 2}, '555_monostable': {'time_s': 10}, '555_pwm': {},
         'lm317': {'vout_min_v': 1.25, 'vout_max_v': 12, 'vin_v': 15}, 'opamp_noninv': {'gain_min': 1, 'gain_max': 11}, 'led': {}}
# แบบอื่นของวงจรที่มีหลายรูป (ตัวต้านทานคงที่ / ปรับค่า / บัฟเฟอร์)
VARIANTS = [('lm317', {'vout_v': 5, 'vin_v': 12}), ('lm317', {'vout_min_v': 5, 'vout_max_v': 12, 'vin_v': 15}),
            ('opamp_noninv', {'gain': 11}), ('opamp_noninv', {'gain': 1}), ('opamp_noninv', {'gain_min': 2, 'gain_max': 20})]
CASES = [(c, SPECS[c]) for c in ALL] + VARIANTS


def spec_of(circuit, extra):
    return check_spec({'circuit': circuit, **extra}).spec


def made(circuit, extra=None):
    s = spec_of(circuit, SPECS[circuit] if extra is None else extra)
    return template(circuit, pick(s), s)
