"""รวมคำตอบกระแสของโมเดลกับตารางอุปกรณ์ (spec 4.3) ตารางคุมไม่ให้โมเดลเดาเกินหรือต่ำเกินไป"""
from dataclasses import dataclass

from .parts import LEVELS, estimate

_MISSING = object()


@dataclass(frozen=True)
class Guess:
    amps: float | None
    by: tuple[str, ...]
    sure: bool
    source: str | None  # 'model', 'table' หรือ None


def _valid(answer, pins):
    if not isinstance(answer, dict) or answer.get('amps') not in LEVELS or isinstance(answer.get('amps'), bool):
        return False
    by, refs = answer.get('by') or (), {p.ref for p in pins}
    return bool(by) and set(by) <= refs


def reconcile(answer, pins, table, est=_MISSING):
    """answer: {'amps', 'by'}, None (โมเดลตอบดูไม่ออก) หรือ 'invalid' (ผิดรูปแบบ/โมเดลไม่พร้อม)
    est: ค่าจากตาราง ถ้าไม่ให้มาจะคำนวณจากขาทั้งเส้น (ใช้ estimate_board ทั้งบอร์ดเพื่อตามกระแสข้าม regulator)"""
    est = estimate(pins, table) if est is _MISSING else est
    table_guess = lambda sure: Guess(est.amps, tuple(est.by), sure, 'table')  # noqa: E731
    if answer is None or not _valid(answer, pins):
        return table_guess(True) if est else Guess(None, (), False, None)
    model = Guess(answer['amps'], tuple(answer['by']), True, 'model')
    if est is None:
        return model
    if model.amps > est.amps or LEVELS.index(est.amps) - LEVELS.index(model.amps) > 1:
        return table_guess(False)
    return model


def ground_guess(guesses):
    """กราวด์รับกระแสกลับจากทุกเส้น ใช้ค่ามากสุดของเส้นไฟที่เดาได้"""
    used = [g for g in guesses.values() if g.amps is not None]
    if not used:
        return Guess(None, (), False, None)
    return Guess(max(g.amps for g in used), (), all(g.sure for g in used),
                 'model' if any(g.source == 'model' for g in used) else 'table')
