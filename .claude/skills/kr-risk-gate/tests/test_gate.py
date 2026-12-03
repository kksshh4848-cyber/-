import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from risk_gate import evaluate  # noqa: E402

OK = dict(has_plan=True, has_stop=True, risk_pct=1.0, position_pct=15)
ACC = 100_000_000
T = date(2026, 12, 3)  # 목요일


def st(*trades):
    return {"trades": [{"date": d, "pnl": p} for d, p in trades], "decisions": []}


def test_clean_allow():
    assert evaluate(st(), ACC, T, OK)["decision"] == "ALLOW"


def test_daily_limit_block():
    assert evaluate(st(("2026-12-03", -2_100_000)), ACC, T, OK)["decision"] == "BLOCK"


def test_daily_warn_at_70pct():
    r = evaluate(st(("2026-12-03", -1_500_000)), ACC, T, OK)
    assert r["decision"] == "WARN"


def test_weekly_and_monthly():
    r = evaluate(st(("2026-11-30", -3_000_000), ("2026-12-01", -2_500_000)), ACC, T, OK)
    assert r["decision"] == "BLOCK" and any("주간" in x for x in r["block_reasons"])
    r = evaluate(st(("2026-12-01", -4_500_000), ("2026-11-02", -4_000_000)), ACC, T, OK)  # 월 한도는 12월분만 집계
    assert all("월간" not in x for x in r["block_reasons"])


def test_streak_cooldown():
    s = st(("2026-12-01", 500_000), ("2026-12-02", -100_000), ("2026-12-02", -100_000), ("2026-12-02", -100_000))
    assert evaluate(s, ACC, T, OK)["decision"] == "BLOCK"           # 12-02 +1일 = 12-03 까지 쿨다운
    assert evaluate(s, ACC, date(2026, 12, 4), OK)["decision"] == "WARN"


def test_win_resets_streak():
    s = st(("2026-12-02", -1), ("2026-12-02", -1), ("2026-12-02", 5), ("2026-12-02", -1))
    assert evaluate(s, ACC, T, OK)["consecutive_losses"] == 1


def test_checklist_blocks():
    bad = dict(has_plan=False, has_stop=False, risk_pct=3, position_pct=40, minutes_since_last_loss=5)
    r = evaluate(st(), ACC, T, bad)
    assert r["decision"] == "BLOCK" and len(r["block_reasons"]) == 5


def test_regime_warn():
    assert evaluate(st(), ACC, T, {**OK, "regime_score": 20})["decision"] == "WARN"
