"""python -m pcb_checker บอร์ด.zip --current +12V=2"""
import argparse
import re
import sys
from pathlib import Path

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
    ap.add_argument('--current', action='append', default=[], metavar='ชื่อเส้น=แอมป์')
    ap.add_argument('--net', action='append', default=[], metavar='ชื่อเส้น@x,y,top',
                    help='ตั้งชื่อเส้นเอง สำหรับ Gerber ที่ไม่มีชื่อเส้น')
    ap.add_argument('-o', '--output', help='ไฟล์ภาพผลลัพธ์ .png')
    args = ap.parse_args(argv)
    try:
        currents = dict(_current(t) for t in args.current)
        nets = [_net(t) for t in args.net]
        board = read_board(args.board)
        for name, x, y, layer in nets:
            if not board.name_net_at(x, y, layer, name):
                raise BoardReadError(f'ไม่มีทองแดงที่ตำแหน่ง {x:g},{y:g} ({layer})')
    except BoardReadError as e:
        print(e)
        return 2

    report = check_board(board, currents, Limits.load())
    print(f'พบ {len(report.issues)} เรื่อง' if report.issues else 'ไม่พบปัญหาในข้อที่ตรวจ')
    for n, issue in enumerate(report.issues, 1):
        print(f'{n}. {issue.text}')
    for text in report.skipped:
        print(f'ไม่ได้ตรวจ - {text}')
    out = args.output or f'{Path(args.board).resolve().stem}_check.png'
    draw(board, report, out)
    print(f'ภาพผลตรวจ: {out}')
    return 1 if report.issues else 0


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    sys.exit(main())
