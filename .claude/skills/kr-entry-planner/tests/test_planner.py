import sys
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

root = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(root / "kr-entry-planner/scripts"), str(root / "kr-stock-data/scripts")]
from entry_planner import KST, is_today_partial, order_prices, plan_one, simulate, state_of, summarize  # noqa: E402


def frame(o, h, l, c, start="2026-01-01"):
    idx = pd.bdate_range(start, periods=len(c))
    return pd.DataFrame({"Open": o, "High": h, "Low": l, "Close": c, "Volume": 1e6}, index=idx).astype(float)


def test_state():
    assert state_of(100, 99, 101) == "↓↑" and state_of(100, 101, 100) == "↑↓" and state_of(100, 100, 100) == "↓↓"


def test_open_hit_and_miss():
    # 매수일(i=3) 시가 100, 다음날 고가 103.5 → +3% 도달
    o = [100, 100, 100, 100, 101, 101, 101]
    h = [101, 101, 101, 101, 103.5, 101, 101]
    l = [99, 99, 99, 99, 100, 100, 100]
    c = [100, 100, 100, 100, 101, 101, 101]
    s = simulate(frame(o, h, l, c), "open+3")
    first = s[s.i == 3].iloc[0]
    assert first.hit and first.path == "직행상승" and abs(first.pnl - 2.75) < 1e-9


def test_limit_fill_rules():
    # 전일종가 100 → -2% 지정가 98. 시가 97(갭하락) → 97에 체결
    o = [100, 100, 100, 97, 99, 99]
    h = [100, 100, 100, 98, 99.5, 99]
    l = [100, 100, 100, 96, 98, 98]
    c = [100, 100, 100, 97.5, 99, 98.5]
    s = simulate(frame(o, h, l, c), "lim2+2")
    r = s[s.i == 3].iloc[0]
    assert r.filled and r.hit  # 97*1.02=98.94 ≤ 다음날 고가 99.5
    # 저가가 지정가보다 높으면 미체결
    l2 = [100, 100, 100, 99, 98, 98]
    s2 = simulate(frame(o, h, l2, c), "lim2+2")
    assert not s2[s2.i == 3].iloc[0].filled


def test_paths_down_then_up():
    o = [100, 100, 100, 100, 96, 99]
    h = [100, 100, 100, 100, 97, 103.5]
    l = [100, 100, 100, 99, 95, 98]
    c = [100, 100, 100, 99.5, 96, 103]
    s = simulate(frame(o, h, l, c), "open+3")
    assert s[s.i == 3].iloc[0].path == "하락후반등"


def test_order_prices_tick():
    op = order_prices("lim2+2", 63_400)
    assert op["buy_price"] == 62_100 and op["sell_price"] == 63_400  # 62,132→62,100(내림), 63,342→63,400(올림)
    assert order_prices("open+3", 382_500)["sell_price"] == 394_000


def test_partial_detection():
    df = frame([1] * 5, [1] * 5, [1] * 5, [1] * 5, start="2026-12-01")
    last = df.index[-1]
    assert is_today_partial(df, datetime(last.year, last.month, last.day, 11, 0, tzinfo=KST))
    assert not is_today_partial(df, datetime(last.year, last.month, last.day, 16, 0, tzinfo=KST))


def test_plan_runs_and_scenarios():
    rng = np.random.default_rng(0)
    c = 100 * np.cumprod(1 + rng.normal(0, 0.03, 300))
    o = c * (1 + rng.normal(0, 0.01, 300)); h = np.maximum(o, c) * 1.03; l = np.minimum(o, c) * 0.97
    df = frame(o, h, l, c)
    p = plan_one(df, "TEST", cash=1_000_000, force_closed=True)
    assert len(p["scenarios"]) == 1 and p["scenarios"][0]["state"] in {"↑↑", "↑↓", "↓↑", "↓↓"}
    last = df.index[-1]
    p2 = plan_one(df, "TEST", now=datetime(last.year, last.month, last.day, 10, 0, tzinfo=KST))
    assert [s["label"] for s in p2["scenarios"]] == ["오늘 상승 마감 시", "오늘 하락 마감 시"]
    t = summarize(simulate(df, "open+3"))
    assert t["n"] > 250 and 0 <= t["hit_pct"] <= 100
