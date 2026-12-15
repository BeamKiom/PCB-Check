"""ดึงเส้นและขาอุปกรณ์จากไฟล์ .kicad_pcb"""
from pcb_checker.kicad import _get, parse


def board_nets(text):
    """คืน {ชื่อเส้น: [{ref, number, value, func, type}]} ข้าม pad ที่ไม่ต่อเส้น"""
    nets = {}
    for fp in parse(text):
        if not isinstance(fp, list) or not fp or fp[0] not in ('footprint', 'module'):
            continue
        prop = {c[1]: c[2] for c in fp if isinstance(c, list) and len(c) > 2 and c[0] == 'property'}
        prop |= {c[1].capitalize(): c[2] for c in fp if isinstance(c, list) and len(c) > 2 and c[0] == 'fp_text'}
        seen = set()
        for pad in fp:
            if not isinstance(pad, list) or not pad or pad[0] != 'pad':
                continue
            net = _get(pad, 'net')
            if not net or not net[-1] or net[-1].startswith('unconnected-') or (pad[1], net[-1]) in seen:
                continue
            seen.add((pad[1], net[-1]))
            func, kind = _get(pad, 'pinfunction'), _get(pad, 'pintype')
            nets.setdefault(net[-1], []).append({
                'ref': prop.get('Reference', '?'), 'number': pad[1], 'value': prop.get('Value', ''),
                'func': func[1] if func else '', 'type': kind[1] if kind else ''})
    return nets
