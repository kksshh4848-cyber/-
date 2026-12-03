import sys
from pathlib import Path

import pytest

root = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(root / "kr-position-sizer/scripts"), str(root / "kr-stock-data/scripts")]
import krlib  # noqa: E402
from position_sizer import size_position  # noqa: E402


@pytest.mark.parametrize("p,t", [(1999, 1), (2000, 5), (4999, 5), (5000, 10), (19999, 10), (20000, 50),
                                 (49999, 50), (50000, 100), (199999, 100), (200000, 500), (499999, 500),
                                 (500000, 1000), (1_000_000, 1000)])
def test_tick(p, t):
    assert krlib.tick_size(p) == t


def test_etf_tick():
    assert krlib.tick_size(1500, etf=True) == 1 and krlib.tick_size(10000, etf=True) == 5


def test_round():
    assert krlib.round_to_tick(70_050, "down") == 70_000
    assert krlib.round_to_tick(70_050, "up") == 70_100
    assert krlib.round_to_tick(70_000, "down") == 70_000  # 정확히 호가면 유지


def test_risk_bound():
    r = size_position(100_000_000, 70_000, stop=66_500, risk_pct=1, max_position_pct=100)
    assert r["binding_constraint"] == "risk"
    assert r["expected_loss_pct"] <= 1.0  # 비용 포함해도 허용 리스크 이하
    assert r["shares"] > 0


def test_cap_bound():
    r = size_position(100_000_000, 70_000, stop=69_000, risk_pct=1, max_position_pct=10)
    assert r["binding_constraint"] == "max_position" and r["position_pct"] <= 10


def test_cash_bound_and_zero():
    assert size_position(100_000_000, 70_000, stop=66_000, cash=1_000_000)["shares"] <= 14
    assert size_position(1_000_000, 700_000, stop=650_000, max_position_pct=10)["shares"] == 0


def test_atr_stop():
    r = size_position(50_000_000, 50_000, atr=1_500, atr_mult=2)
    assert r["stop"] == 47_000


def test_invalid():
    with pytest.raises(ValueError):
        size_position(1e7, 1000, stop=1100)
    with pytest.raises(ValueError):
        size_position(1e7, 1000)
