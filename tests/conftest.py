"""สร้างบอร์ดเล็ก ๆ เป็นไฟล์ Gerber จริงสำหรับทดสอบ"""
import pytest


@pytest.fixture(autouse=True)
def fresh_rates():
    """ทุกเทสต์มาจาก IP เดียวกัน ต้องเริ่มนับโควตาใหม่ทุกครั้ง"""
    from web import app
    for rate in app.RATES.values():
        rate.hits.clear()

OUTLINE = [(0, 0, 20, 0), (20, 0, 20, 20), (20, 20, 0, 20), (0, 20, 0, 0)]


def _c(v):
    return str(round(v * 1_000_000))


def gerber(items, unit='MM'):
    """items: ('line', x1, y1, x2, y2, width, net) | ('pad', x, y, dia, net) | ('rect', x, y, w, h, net, 'D'/'C')"""
    sizes = sorted({i[5] for i in items if i[0] == 'line'} | {i[3] for i in items if i[0] == 'pad'})
    code = {s: 10 + n for n, s in enumerate(sizes)}
    out = ['%FSLAX46Y46*%', f'%MO{unit}*%', '%LPD*%'] + [f'%ADD{code[s]}C,{s}*%' for s in sizes] + ['G01*']
    for i in items:
        net = i[6] if i[0] == 'line' else i[4] if i[0] == 'pad' else i[5]
        if net:
            out.append(f'%TO.N,{net}*%')
        if i[0] == 'line':
            _, x1, y1, x2, y2, w, _ = i
            out += [f'D{code[w]}*', f'X{_c(x1)}Y{_c(y1)}D02*', f'X{_c(x2)}Y{_c(y2)}D01*']
        elif i[0] == 'pad':
            _, x, y, d, _ = i
            out += [f'D{code[d]}*', f'X{_c(x)}Y{_c(y)}D03*']
        else:
            _, x, y, w, h, _, pol = i
            pts = [(x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y)]
            out += [f'%LP{pol}*%', 'G36*', f'X{_c(x)}Y{_c(y)}D02*']
            out += [f'X{_c(a)}Y{_c(b)}D01*' for a, b in pts[1:]] + ['G37*', '%LPD*%']
        if net:
            out.append('%TD*%')
    return '\n'.join(out + ['M02*', ''])


def drill(holes, unit='METRIC'):
    """holes: (x, y, dia)"""
    sizes = sorted({h[2] for h in holes})
    out = ['M48', unit] + [f'T{n + 1}C{s:.3f}' for n, s in enumerate(sizes)] + ['%', 'G90', 'G05']
    for n, s in enumerate(sizes):
        out.append(f'T{n + 1}')
        out += [f'X{x:.4f}Y{y:.4f}' for x, y, d in holes if d == s]
    return '\n'.join(out + ['M30', ''])


@pytest.fixture
def make_board(tmp_path):
    """คืนโฟลเดอร์ Gerber ชื่อไฟล์แบบ KiCad"""
    def make(top=(), bottom=(), pth=(), npth=(), outline=OUTLINE, unit='MM'):
        d = tmp_path / 'board'
        d.mkdir(exist_ok=True)
        (d / 'b-F_Cu.gbr').write_text(gerber(top, unit))
        (d / 'b-B_Cu.gbr').write_text(gerber(bottom, unit))
        if outline:
            (d / 'b-Edge_Cuts.gbr').write_text(gerber([('line', *o, 0.05, None) for o in outline], unit))
        if pth:
            (d / 'b-PTH.drl').write_text(drill(pth))
        if npth:
            (d / 'b-NPTH.drl').write_text(drill(npth))
        return d
    return make
