import sys
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

root = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(root / "kr-pullback-finder/scripts"), str(root / "kr-stock-data/scripts")]
from find_pullbacks import KST, apply_universe, backtest, find_events, grade, outcome, scan, status  # noqa: E402


def frame(c, start="2026-01-01", vol=1e7):
    c = np.asarray(c, float)
    idx = pd.bdate_range(start, periods=len(c))
    return pd.DataFrame({"Open": c, "High": c * 1.01, "Low": c * 0.99, "Close": c, "Volume": vol}, index=idx)


FLAT = [100.0] * 25


def test_one_day_half_giveback():
    c = FLAT + [102, 104, 106, 108, 103]          # 4일 +8% → 1일 만에 5/8=62.5% 반납
    ev = find_events(np.array(c))
    assert len(ev) == 1 and ev[0]["run"] == 4 and ev[0]["k"] == 1 and round(ev[0]["retr"], 1) == 62.5


def test_two_day_giveback_and_not_enough():
    c = FLAT + [102, 104, 106, 108, 106, 103.5]   # 1일차 25%, 2일차 56% → k=2
    ev = find_events(np.array(c))
    assert ev[0]["k"] == 2 and ev[0]["t"] == len(c) - 1
    assert find_events(np.array(FLAT + [102, 104, 106, 108, 107, 106.5])) == []  # 반납 부족


def test_run_too_short():
    assert find_events(np.array(FLAT + [102, 104, 101])) == []                  # 2일 상승


def test_grade():
    e = dict(run=4, retr=60, gain=8)
    assert grade(e) == "A" and grade(dict(run=4, retr=60, gain=3)) == "B"
    assert grade(dict(run=3, retr=60, gain=8), 2000) == "C" and grade(dict(run=5, retr=120, gain=8), 2000) == "C"


def test_outcome_hit():
    df = frame(FLAT + [102, 104, 106, 108, 103, 104, 106.5, 105])
    t = 29
    r = outcome(df, t, 0.03, 3)  # 103*1.03=106.09, 다음날 고가 105.04, 다다음날 107.565 → 도달
    assert r["hit"] and abs(r["pnl"] - 2.75) < 1e-9


def test_scan_signal_and_watch():
    stocks = {"AAA": frame(FLAT + [102, 104, 106, 108, 103], vol=2e7),   # 신호, 거래대금 ≈ 20억
              "BBB": frame(FLAT + [101, 102, 103, 104, 105])}            # 5일 연속 상승 → 감시
    now = datetime(2026, 12, 31, 16, 0, tzinfo=KST)
    res = scan(stocks, {"AAA": "에이"}, min_value_eok=10, cash=1_000_000, now=now)
    s = res["signals"][0]
    assert s["name"] == "에이" and s["grade"] == "A" and s["buy"] == 103 and s["sell"] == 107 and s["shares"] == 9707
    assert res["watch"][0]["code"] == "BBB"


def test_backtest_runs():
    rng = np.random.default_rng(1)
    c = 100 * np.cumprod(1 + rng.normal(0.001, 0.02, 400))
    st = backtest({"X": frame(c)}, 0)
    assert set(st) <= {"A", "B", "C"} and all("3d" in v for v in st.values())


def test_universe_filter_and_status():
    now = datetime(2026, 12, 31, 16, 0, tzinfo=KST)
    big = frame(FLAT + [102, 104, 106, 108, 103], vol=2e8)      # 거래대금 ≈ 200억
    small = frame(FLAT + [102, 104, 106, 108, 103], vol=1e6)    # ≈ 1억
    u = apply_universe({"BIG": big, "SML": small, "MID": big}, {"BIG": 30e12, "SML": 30e12, "MID": 13e12}, 20, 100, now)
    assert list(u) == ["BIG"]
    st = status(big)
    assert st["streak"] == -1 and st["rally_run"] == 4 and st["retr_pct"] == 62 and st["days_since_peak"] == 1


def test_retr_40_band_is_grade_b():
    c = np.array(FLAT + [102, 104, 106, 108, 104.8])   # 8 상승 중 3.2 반납 = 40%
    assert find_events(c) == [] and len(find_events(c, retr=0.4)) == 1
    e = find_events(c, retr=0.4)[0]
    assert grade(e) == "B" and grade(dict(run=4, retr=55, gain=8)) == "A"
