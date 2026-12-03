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
