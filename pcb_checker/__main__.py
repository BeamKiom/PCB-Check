"""python -m pcb_checker บอร์ด.zip --current +12V=2"""
import argparse
import re
import sys
from pathlib import Path

from .easyeda import DesignReadError, apply_design, read_design
from .reader import BoardReadError, read_board
from .report import draw
from .rules import Limits, check_board


def _current(text):
    net, _, amps = text.rpartition('=')
    if not net or not re.fullmatch(r'\d*\.?\d+', amps) or float(amps) <= 0:
        raise BoardReadError(f'กระแส "{text}" ไม่ถูกรูปแบบ ตัวอย่าง: +12V=2')
    return net, float(amps)


def _net(text):
    m = re.fullmatch(r'(.+)@(-?[\d.]+),(-?[\d.]+),(top|bottom)', text)
    if not m:
        raise BoardReadError(f'ตำแหน่งเส้น "{text}" ไม่ถูกรูปแบบ ตัวอย่าง: +12V@10.5,20,top')
    return m[1], float(m[2]), float(m[3]), m[4]


def main(argv=None):
    ap = argparse.ArgumentParser(prog='pcb_checker', description='ตรวจ PCB จากไฟล์ Gerber')
    ap.add_argument('board', help='ไฟล์ .zip หรือโฟลเดอร์ของ Gerber')
    ap.add_argument('--design', metavar='ไฟล์.json', help='ไฟล์ต้นฉบับ PCB ของ EasyEDA เพื่ออ่านชื่อเส้นและอุปกรณ์')
    ap.add_argument('--nets', action='store_true', help='แสดงชื่อเส้นทั้งหมดแล้วจบ')
    ap.add_argument('--current', action='append', default=[], metavar='ชื่อเส้น=แอมป์')
    ap.add_argument('--net', action='append', default=[], metavar='ชื่อเส้น@x,y,top',
                    help='ตั้งชื่อเส้นเอง สำหรับ Gerber ที่ไม่มีชื่อเส้น')
    ap.add_argument('-o', '--output', help='ไฟล์ภาพผลลัพธ์ .png')
    args = ap.parse_args(argv)
    try:
        currents = dict(_current(t) for t in args.current)
        nets = [_net(t) for t in args.net]
        board = read_board(args.board)
        if args.design:
            apply_design(board, read_design(args.design))
        for name, x, y, layer in nets:
            if not board.name_net_at(x, y, layer, name):
                raise BoardReadError(f'ไม่มีทองแดงที่ตำแหน่ง {x:g},{y:g} ({layer})')
    except (BoardReadError, DesignReadError) as e:
        print(e)
        return 2

    if args.nets:
        for name in board.net_names:
            pins = ', '.join(f'{p.ref}.{p.number} ({p.value})' for p in board.net_pins.get(name, []))
            print(f'{name}: {pins}')
        return 0

    report = check_board(board, currents, Limits.load())
    count = len(report.issues) + bool(report.outline_open)
    print(f'พบ {count} เรื่อง' if count else 'ไม่พบปัญหาในข้อที่ตรวจ')
    for n, issue in enumerate(report.issues, 1):
        print(f'{n}. {issue.text}')
    if report.outline_open:
        print(f'{count}. {report.outline_open.text}')
    for text in report.passed:
        print(f'ผ่าน - {text}')
    for text in report.skipped:
        print(f'ไม่ได้ตรวจ - {text}')
    out = args.output or f'{Path(args.board).resolve().stem}_check.png'
    draw(board, report, out)
    print(f'ภาพผลตรวจ: {out}')
    return 1 if count else 0


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    sys.exit(main())
