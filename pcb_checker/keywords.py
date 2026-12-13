"""กฎจับคำ ใช้เป็นคู่เทียบตอนวัดผล และใช้แทนโมเดลเมื่อโมเดลไม่พร้อม"""
import re

GROUND = re.compile(r'(?<![A-Z])([ADPS]?GND[ADPS]?|GROUND|VSS[A-Z]?|EPAD)(?![A-Z])', re.I)
SUPPLY = re.compile(
    r'(?<![A-Z0-9])(V(CC|DD|IN|OUT|BUS|BAT|SYS|REF|MOT|PP|EE|IO|M|S)[A-Z]{0,3}\d*|[+-]?\d+V\d*|[+-]?\d*V\d+'
    r'|[+-]?\d+\.\d+V|V?BATT?[+-]?|LIPO|PWR|POWER|VPWR|AVCC|AVDD|DVDD|IOVDD)(?![A-Z])', re.I)


def keyword_rule(name):
    """กฎจับคำที่ใช้เป็นคู่เทียบ เห็นแค่ชื่อเส้น"""
    if GROUND.search(name or ''):
        return 'ground'
    return 'power' if SUPPLY.search(name or '') else 'signal'
