import subprocess
import sys

from pcb_checker.__main__ import main


def test_cli_prints_issue_and_writes_png(make_board, tmp_path, capsys):
    d = make_board(top=[('line', 5, 5, 15, 5, 0.254, '+12V')])
    out = tmp_path / 'r.png'
    assert main([str(d), '--current', '+12V=2', '-o', str(out)]) == 1
    text = capsys.readouterr().out
    assert 'พบ 1 เรื่อง' in text and '+12V' in text
    assert out.read_bytes()[:4] == b'\x89PNG'


def test_cli_clean_board_still_lists_what_was_skipped(make_board, tmp_path, capsys):
    d = make_board(top=[('line', 5, 5, 15, 5, 1, 'A')])
    assert main([str(d), '-o', str(tmp_path / 'r.png')]) == 0
    assert 'ไม่ได้ตรวจ' in capsys.readouterr().out


def test_cli_names_net_by_position(make_board, tmp_path, capsys):
    d = make_board(top=[('line', 5, 5, 15, 5, 0.254, None)])
    assert main([str(d), '--net', '+12V@10,5,top', '--current', '+12V=2', '-o', str(tmp_path / 'r.png')]) == 1


def test_cli_bad_input_is_one_thai_line(tmp_path, capsys):
    assert main([str(tmp_path / 'x.zip')]) == 2
    assert main([str(tmp_path), '--current', 'abc']) == 2
    assert 'ไม่พบไฟล์' in capsys.readouterr().out


def test_runs_as_module(tmp_path):
    r = subprocess.run([sys.executable, '-m', 'pcb_checker', str(tmp_path / 'x.zip')], capture_output=True)
    assert r.returncode == 2 and 'ไม่พบไฟล์' in r.stdout.decode('utf-8')
