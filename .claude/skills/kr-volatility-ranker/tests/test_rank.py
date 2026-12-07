import sys
from pathlib import Path

import numpy as np
import pandas as pd

root = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(root / "kr-volatility-ranker/scripts"), str(root / "kr-stock-data/scripts")]
from rank_volatility import metrics, rank  # noqa: E402


def mk(close, spread):
    close = np.asarray(close, float)
    idx = pd.bdate_range("2026-01-01", periods=len(close))
    return pd.DataFrame({"Open": close, "High": close * (1 + spread), "Low": close * (1 - spread),
                         "Close": close, "Volume": 1e6}, index=idx)


def test_metrics_range():
    m = metrics(mk(np.full(30, 100.0), 0.03))
    assert abs(m["avg_intraday_range_pct"] - 6.0) < 1e-6 and m["days_high_up_3pct"] == 21 and m["days_high_up_5pct"] == 0


def test_rank_order_and_marcap_filter():
    s = {"A": mk(np.full(30, 100.0), 0.01), "B": mk(np.full(30, 100.0), 0.04), "C": mk(np.full(30, 100.0), 0.05)}
    r = rank(s, {"A": 20e12, "B": 20e12, "C": 1e12})
    assert [x["code"] for x in r] == ["B", "A"]  # C 는 시총 미달


def test_flags_and_exclude():
    falling = mk(np.linspace(100, 70, 30), 0.03)
    r = rank({"F": falling}, {"F": 20e12})
    assert "하락중" in r[0]["flags"]
    assert rank({"F": falling}, {"F": 20e12}, exclude_flags=("하락중",)) == []


def test_short_history():
    assert metrics(mk(np.full(10, 100.0), 0.02)) is None


def test_value_sort_and_filter():
    a = mk(np.full(30, 100.0), 0.05); a["Volume"] = 1e5   # 출렁임 크지만 거래 적음 (거래대금 0.1억)
    b = mk(np.full(30, 100.0), 0.02); b["Volume"] = 1e8   # 거래대금 100억
    r = rank({"A": a, "B": b}, {"A": 20e12, "B": 20e12}, sort="value")
    assert [x["code"] for x in r] == ["B", "A"] and r[0]["avg_value_eok"] == 100 and r[0]["value_pctile"] == 100
    assert [x["code"] for x in rank({"A": a, "B": b}, {"A": 20e12, "B": 20e12}, sort="range")] == ["A", "B"]
    assert [x["code"] for x in rank({"A": a, "B": b}, {"A": 20e12, "B": 20e12}, min_value_eok=50)] == ["B"]


def test_turnover_and_dry_flag():
    d = mk(np.full(30, 100.0), 0.03); d.iloc[-5:, d.columns.get_loc("Volume")] = 1e5
    m = metrics(d, shares=1e8)
    assert m["value_5d_ratio"] < 0.6 and m["turnover_pct"] is not None
    assert "거래식음" in rank({"D": d}, {"D": 20e12})[0]["flags"]


def test_drop_partial_today():
    from datetime import datetime, timedelta, timezone
    import krlib
    df = mk(np.full(5, 100.0), 0.01); last = df.index[-1]
    kst = timezone(timedelta(hours=9))
    assert len(krlib.drop_partial_today(df, datetime(last.year, last.month, last.day, 11, tzinfo=kst))) == 4
    assert len(krlib.drop_partial_today(df, datetime(last.year, last.month, last.day, 16, tzinfo=kst))) == 5


def test_spike_flag():
    d = mk(np.full(30, 100.0), 0.03); d.iloc[-1, d.columns.get_loc("Volume")] = 3e6
    assert "거래폭증" in rank({"D": d}, {"D": 20e12})[0]["flags"]
