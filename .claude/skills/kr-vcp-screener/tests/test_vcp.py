import sys
from pathlib import Path

import numpy as np
import pandas as pd

root = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(root / "kr-vcp-screener/scripts"), str(root / "kr-stock-data/scripts")]
from screen_vcp import analyze, zigzag  # noqa: E402


def path(points, n_per_leg):
    out = []
    for (a, b), n in zip(zip(points[:-1], points[1:]), n_per_leg):
        out += list(np.linspace(a, b, n, endpoint=False))
    out.append(points[-1])
    return np.array(out)


def frame(close, vol):
    idx = pd.bdate_range("2024-01-01", periods=len(close))
    return pd.DataFrame({"Open": close, "High": close * 1.004, "Low": close * 0.996, "Close": close, "Volume": vol}, index=idx)


def vcp_series(last_leg_top=198.0):
    # 상승 → 20% / 10% / 5% 수축 → 피벗(200) 직전
    pts = [100, 200, 160, 200, 180, 200, 190, last_leg_top]
    legs = [250, 25, 25, 20, 20, 15, 12]
    c = path(pts, legs)
    vol = np.concatenate([np.full(len(c) - 30, 1_000_000.0), np.full(30, 500_000.0)])
    return c, vol


def test_vcp_detected():
    c, vol = vcp_series()
    bench = pd.Series(np.linspace(100, 110, len(c)), index=frame(c, vol).index)
    r = analyze(frame(c, vol), bench)
    assert r["valid_vcp"] and r["contractions_pct"][0] > r["contractions_pct"][-1]
    assert r["state"] == "돌파직전" and r["volume_dryup"] and r["score"] >= 80
    assert r["suggested_stop"] < r["suggested_entry"]


def test_downtrend_rejected():
    c = np.linspace(200, 100, 400)
    r = analyze(frame(c, np.full(400, 1e6)), pd.Series(np.linspace(100, 110, 400), index=frame(c, np.ones(400)).index))
    assert not r["valid_vcp"] and r["trend_passed"] <= 3


def test_expanding_not_vcp():
    pts = [100, 200, 190, 200, 170, 200, 140, 198]  # 수축이 아니라 확대
    c = path(pts, [250, 25, 25, 20, 20, 15, 12])
    r = analyze(frame(c, np.full(len(c), 1e6)), pd.Series(np.linspace(100, 110, len(c)), index=frame(c, np.ones(len(c))).index))
    assert not r["valid_vcp"]


def test_short_history_none():
    assert analyze(frame(np.linspace(1, 2, 100), np.ones(100))) is None


def test_zigzag_alternates():
    c = path([100, 120, 100, 120, 100], [10, 10, 10, 10])
    kinds = [p[2] for p in zigzag(c * 1.001, c * 0.999, 0.05)]
    assert len(kinds) >= 3 and all(a != b for a, b in zip(kinds, kinds[1:]))


def test_result_json_serializable():
    import json
    c, vol = vcp_series()
    r = analyze(frame(c, vol), pd.Series(np.linspace(100, 110, len(c)), index=frame(c, vol).index))
    json.dumps(r)  # numpy 타입이 남아 있으면 TypeError
