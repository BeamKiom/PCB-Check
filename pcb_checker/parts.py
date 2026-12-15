"""ตารางอุปกรณ์ และกติกาประเมินกระแสของเส้นไฟจากอุปกรณ์ที่ต่ออยู่ (ใช้ทั้งติดเฉลยและคุมคำตอบโมเดล)"""
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

LEVELS = (0.1, 0.3, 0.5, 1, 2, 3, 5, 10)
PACKAGE = re.compile(r'\(.*?\)')


def round_up(amps):
    return next((x for x in LEVELS if x >= amps - 1e-9), LEVELS[-1])


@dataclass(frozen=True)
class Part:
    family: str
    kind: str          # source, regulator, load, led, polar_cap
    amps: float
    pattern: str
    names: tuple = ()
    test_only: tuple = ()
    pins: dict = field(default_factory=dict, compare=False, hash=False)
    needs: tuple = ()
    source: str = ''
    ref: str = ''
    amps_from_value: bool = False
    amps_by_name: dict = field(default_factory=dict, compare=False, hash=False)

    def amps_for(self, value):
        """กระแสของอุปกรณ์ตัวนี้ บางตระกูลอ่านจากชื่อ เช่น ฟิวส์ 2A"""
        text = _clean(value)
        if self.amps_from_value and (m := re.search(r'(\d+(?:\.\d+)?)\s*(M?A)\b', text)):
            return float(m[1]) / (1000 if m[2] == 'MA' else 1)
        return next((a for k, a in self.amps_by_name.items() if text.startswith(k)), self.amps)


@dataclass(frozen=True)
class Estimate:
    amps: float
    by: tuple


def _clean(value):
    return ' '.join(PACKAGE.sub(' ', value or '').upper().split())


class Table:
    def __init__(self, parts, hide_test_only=False):
        self.parts = parts
        self.hide = hide_test_only
        self._re = [(p, re.compile(p.pattern)) for p in parts]
        self._hidden = tuple(_clean(n) for p in parts for n in p.test_only)

    @classmethod
    def load(cls, path=Path(__file__).with_name('parts.json'), hide_test_only=False):
        data = json.loads(Path(path).read_text(encoding='utf-8'))['parts']
        parts = [Part(**{**d, 'names': tuple(d.get('names', ())), 'test_only': tuple(d.get('test_only', ())),
                         'needs': tuple(d.get('needs', ())),
                         'pins': {k: tuple(v) for k, v in d.get('pins', {}).items()}}) for d in data]
        return cls(parts, hide_test_only)

    def match(self, value):
        text = _clean(value)
        if not text:
            return None
        for candidate in (text, *text.split()):
            if self.hide and candidate.startswith(self._hidden):
                return None
            for part, rx in self._re:
                if rx.fullmatch(candidate):
                    return part
        return None


def pin_role(part, pin):
    """หน้าที่ของขาตามตาราง ดูชื่อขาก่อนเลขขา คืน None ถ้าไม่รู้"""
    for key in filter(None, (_clean(pin.func), _clean(pin.number))):
        for role, names in part.pins.items():
            if key in {_clean(n) for n in names}:
                return role
    return None


def estimate(pins, table):
    """กระแสของเส้นจากขาที่เห็น: ต้นทางใช้ค่าสูงสุด ไม่มีต้นทางใช้ผลรวมปลายทาง ไม่รู้จักเลยคืน None"""
    sources, sinks = {}, {}
    for pin in pins:
        part = table.match(pin.value)
        if part is None or part.kind == 'polar_cap':
            continue
        role = pin_role(part, pin)
        amps = part.amps_for(pin.value)
        if part.kind == 'regulator':
            if role == 'out':
                sources[pin.ref] = amps
            elif role == 'in':
                sinks[pin.ref] = amps
        elif part.kind == 'source':
            if role == 'out' or not part.pins:
                sources[pin.ref] = amps
        elif not part.pins or role == 'supply':
            sinks[pin.ref] = amps
    if sources:
        return Estimate(round_up(max(sources.values())), tuple(sorted(sources)))
    if sinks:
        return Estimate(round_up(sum(sinks.values())), tuple(sorted(sinks)))
    return None
