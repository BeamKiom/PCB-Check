"""แก้ไฟล์ Gerber ที่ระดับข้อความ: ทุกตัวอักษรที่ไม่ได้แก้คงเดิม (ชื่อเส้น %TO และข้อมูลไฟล์ %TF ไม่หาย)

ใช้ร่วมกันระหว่างปุ่ม A (ขยายเส้น) และปุ่ม B (จัดเส้นใหม่)
"""
import re

TOKEN = re.compile(r'%[^%]*%|[^%*]*\*')
WORD = re.compile(r'([GDXYIJ])([+-]?\d+)')


class GerberText:
    def __init__(self, text):
        self.source = text
        fmt = re.search(r'%FS([LT])?A?X(\d)(\d)Y(\d)(\d)', text)
        self.trailing, self.ix, self.dx, self.iy, self.dy = (
            (fmt[1] == 'T', int(fmt[2]), int(fmt[3]), int(fmt[4]), int(fmt[5])) if fmt else (False, 3, 4, 3, 4))
        self.scale = 25.4 if re.search(r'%MOIN', text) else 1.0  # หน่วยไฟล์ -> mm
        self.tokens = list(TOKEN.finditer(text))
        self.next_code = max([int(c) for c in re.findall(r'%ADD(\d+)', text)] + [9]) + 1
        self.sizes = {}     # ความกว้าง mm -> เลขหัวปากกาใหม่
        self.before, self.after, self.moved = {}, {}, set()
        self.tail = []

    def _num(self, v, i, d):
        if self.trailing:
            sign = '-' if v.startswith('-') else ''
            v = sign + v.lstrip('+-').ljust(i + d, '0')
        return int(v) / 10 ** d * self.scale

    def draws(self):
        """คำสั่ง D01 นอกพื้นที่ region: (ลำดับ token, จุดเริ่ม mm, จุดปลาย mm, หัวปากกา)"""
        x = y = 0.0
        aperture, region = None, False
        for n, m in enumerate(self.tokens):
            tok = m.group()
            if tok.startswith('%'):
                continue
            start, op = (x, y), None
            for w, v in WORD.findall(tok):
                if w == 'G' and int(v) in (36, 37):
                    region = int(v) == 36
                elif w == 'X':
                    x = self._num(v, self.ix, self.dx)
                elif w == 'Y':
                    y = self._num(v, self.iy, self.dy)
                elif w == 'D':
                    if int(v) >= 10:
                        aperture = int(v)
                    else:
                        op = int(v)
            if op == 1 and not region and aperture is not None:
                yield n, start, (x, y), aperture

    def aperture(self, width):
        key = round(width, 4)
        if key not in self.sizes:
            self.sizes[key], self.next_code = self.next_code, self.next_code + 1
        return self.sizes[key]

    def wrap(self, n, width, back):
        """วาดคำสั่งที่ n ด้วยหัวปากกากว้าง width แล้วกลับไปใช้หัวปากกาเดิม back"""
        self.before[n] = f'D{self.aperture(width)}*\n'
        self.after[n] = f'\nD{back}*'

    def move_only(self, n):
        """ลบเส้นของคำสั่งที่ n แต่ยังย้ายจุดปัจจุบันไปที่ปลายเส้น คำสั่งถัดไปจึงเริ่มจากที่เดิม"""
        self.moved.add(n)

    def add_wire(self, width, pts):
        code = self.aperture(width)
        self.tail += [f'D{code}*', f'X{self._fmt(pts[0][0], self.ix, self.dx)}Y{self._fmt(pts[0][1], self.iy, self.dy)}D02*']
        self.tail += [f'X{self._fmt(x, self.ix, self.dx)}Y{self._fmt(y, self.iy, self.dy)}D01*' for x, y in pts[1:]]

    def _fmt(self, v, i, d):
        n = round(v / self.scale * 10 ** d)
        return ('-' if n < 0 else '') + str(abs(n)).zfill(i + d)

    @property
    def changed(self):
        return bool(self.before or self.moved or self.tail)

    def text(self):
        if not self.changed:
            return self.source
        defs = '\n'.join(f'%ADD{code}C,{w / self.scale:.6f}*%' for w, code in self.sizes.items())
        last_def = max((n for n, m in enumerate(self.tokens) if m.group().startswith(('%AD', '%AM'))), default=-1)
        end = max((n for n, m in enumerate(self.tokens) if m.group().strip().startswith('M02')), default=len(self.tokens))
        out, pos, text = [], 0, self.source
        if last_def < 0 and defs:
            out.append(defs + '\n')
        for n, m in enumerate(self.tokens):
            out.append(text[pos:m.start()])
            if n == end and self.tail:
                out.append('\nG01*\n%LPD*%\n' + '\n'.join(self.tail) + '\n')
            out.append(self.before.get(n, ''))
            out.append(m.group().replace('D01*', 'D02*').replace('D1*', 'D02*') if n in self.moved else m.group())
            out.append(self.after.get(n, ''))
            if n == last_def and defs:
                out.append('\n' + defs)
            pos = m.end()
        out.append(text[pos:])
        if end == len(self.tokens) and self.tail:
            out.append('\nG01*\n%LPD*%\n' + '\n'.join(self.tail) + '\nM02*\n')
        return ''.join(out)


def near(p, q, tol=2e-3):
    return abs(p[0] - q[0]) < tol and abs(p[1] - q[1]) < tol
