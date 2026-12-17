"""อ่าน/เขียน S-expression ของ KiCad แบบย่อ: list ซ้อน list, atom เป็น str, สตริงในเครื่องหมายคำพูดเป็น Quoted"""
import re

TOKEN = re.compile(r'\s*(?:(\()|(\))|"((?:[^"\\]|\\.)*)"|([^\s()"]+))', re.S)


class Quoted(str):
    """สตริงที่มาจาก "..." ในไฟล์ (เขียนกลับพร้อมเครื่องหมายคำพูด)"""


def parse(text):
    stack, out = [[]], None
    pos = 0
    while pos < len(text):
        m = TOKEN.match(text, pos)
        if not m or m.end() == pos:
            if text[pos:].strip():
                raise ValueError(f'อ่านไม่ได้ที่ตำแหน่ง {pos}')
            break
        pos = m.end()
        if m[1]:
            stack.append([])
        elif m[2]:
            if len(stack) < 2:
                raise ValueError('วงเล็บปิดเกิน')
            done = stack.pop()
            stack[-1].append(done)
        elif m[3] is not None:
            stack[-1].append(Quoted(m[3].replace('\\"', '"').replace('\\\\', '\\')))
        else:
            stack[-1].append(m[4])
    if len(stack) != 1:
        raise ValueError('วงเล็บไม่ครบ')
    out = stack[0]
    return out[0] if len(out) == 1 else out


def q(text):
    return '"' + str(text).replace('\\', '\\\\').replace('"', '\\"') + '"'


def dump(node, indent=0):
    if not isinstance(node, list):
        return q(node) if isinstance(node, Quoted) else str(node)
    pad = '\t' * indent
    simple = all(not isinstance(x, list) for x in node)
    if simple:
        return pad + '(' + ' '.join(dump(x) for x in node) + ')'
    head = [x for x in node if not isinstance(x, list)]
    lines = [pad + '(' + ' '.join(dump(x) for x in head)]
    for x in node:
        if isinstance(x, list):
            lines.append(dump(x, indent + 1))
    return '\n'.join(lines) + '\n' + pad + ')'


def find(node, name):
    """ลูกตัวแรกที่ขึ้นต้นด้วย name"""
    return next((x for x in node if isinstance(x, list) and x and x[0] == name), None)


def find_all(node, name):
    return [x for x in node if isinstance(x, list) and x and x[0] == name]
