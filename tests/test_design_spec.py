from pcb_checker.design.spec import check_spec


def test_fills_defaults_and_marks_them():
    c = check_spec({'circuit': '555_astable', 'freq_hz': 2, 'duty': None, 'supply_v': None})
    assert c.problem is None and c.spec['supply_v'] == 9 and c.spec['duty'] == 0.5
    assert set(c.guessed) == {'supply_v', 'duty'}


def test_lm317_vin_default_is_vout_plus_3():
    c = check_spec({'circuit': 'lm317', 'vout_v': 5})
    assert c.spec['vin_v'] == 8 and c.spec['load_a'] == 0.5


def test_out_of_range_is_refused_in_thai():
    assert 'Vin' in check_spec({'circuit': 'lm317', 'vout_v': 12, 'vin_v': 12}).problem
    assert check_spec({'circuit': '555_astable', 'freq_hz': 1e6}).problem
    assert check_spec({'circuit': 'opamp_noninv', 'gain': 500}).problem
    assert check_spec({'circuit': '555_pwm', 'load_a': 8}).problem


def test_bad_shapes_do_not_crash():
    assert check_spec({'circuit': 'radio'}).problem
    assert check_spec({'circuit': 'unknown'}).problem.startswith('ทำได้เฉพาะ')
    assert check_spec({'circuit': 'led', 'supply_v': 'เก้า'}).problem
    assert check_spec({'circuit': 'led', 'supply_v': 9, 'colour': 'red'}).problem
    assert check_spec([]).problem


def test_lm317_default_vin_is_not_rejected_by_rounding():
    """Vin ที่เดาให้คือ Vout + 3 พอดี (4.8 − 3 ในทศนิยมได้ 1.7999…) ต้องไม่ถูกปฏิเสธ"""
    for v in (1.8, 2.5, 3.3, 5, 6, 9, 12):
        assert check_spec({'circuit': 'lm317', 'vout_v': v}).problem is None, v
