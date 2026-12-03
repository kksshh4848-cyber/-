import sys
from pathlib import Path

import numpy as np
import pandas as pd

root = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(root / "kr-market-regime/scripts"), str(root / "kr-stock-data/scripts")]
from market_regime import distribution_days, score_regime  # noqa: E402


def mk(close, vol=None):
    close = np.asarray(close, float)
    idx = pd.bdate_range("2023-01-02", periods=len(close))
    return pd.DataFrame({"Open": close, "High": close * 1.003, "Low": close * 0.997, "Close": close,
                         "Volume": np.full(len(close), 1e6) if vol is None else vol}, index=idx)


def test_bull_vs_bear():
    n = 300
    bull = {f"{i:06d}": mk(np.linspace(100, 160, n) * (1 + 0.01 * np.sin(i))) for i in range(30)}
    bear = {f"{i:06d}": mk(np.linspace(160, 100, n)) for i in range(30)}
    rb = score_regime(mk(np.linspace(100, 160, n)), bull)
    rr = score_regime(mk(np.linspace(160, 100, n)), bear)
    assert rb["score"] > 75 and rb["suggested_equity_exposure_pct"][0] >= 80
    assert rr["score"] < 35 and rr["suggested_equity_exposure_pct"][1] <= 20


def test_distribution_days():
    c = np.full(60, 100.0)
    vol = np.full(60, 1e6)
    for k in (40, 45, 50):          # 하락+거래량 증가 3회
        c[k:] *= 0.99
        vol[k] = 2e6
    assert distribution_days(mk(c, vol)) == 3
