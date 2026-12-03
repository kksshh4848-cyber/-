import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from screen_value_dividend import screen  # noqa: E402

COLS = "Code,Name,Close,Marcap,PER,PBR,EPS,BPS,DPS,DPS_1,DPS_2"
ROWS = [
    "000001,좋은배당,10000,5e11,6,0.6,1666,16000,500,450,400",   # 통과: yield5 ROE10.4 payout30
    "000002,고PER,10000,5e11,25,0.9,400,11000,400,400,400",       # PER 탈락
    "000003,적자,10000,5e11,-5,0.8,-500,12000,300,300,300",       # 적자 탈락
    "000004,과다배당,10000,5e11,8,0.8,1250,12000,1200,1000,900",  # 배당성향 96% 탈락
    "000005,소형,10000,1e10,6,0.6,1666,16000,500,450,400",        # 시총 탈락
    "000006,배당감소,10000,5e11,7,0.7,1428,15000,400,500,450",    # 통과하나 비감소 X
]


@pytest.fixture
def df():
    return pd.DataFrame([r.split(",") for r in ROWS], columns=COLS.split(","))


def test_filters(df):
    r = screen(df)
    assert set(r["Code"]) == {"000001", "000006"}
    assert r.iloc[0]["Code"] == "000001"  # 배당 지속성 가점으로 우위


def test_require_nondecreasing(df):
    assert list(screen(df, require_dps_nondecreasing=True)["Code"]) == ["000001"]


def test_missing_cols():
    with pytest.raises(ValueError):
        screen(pd.DataFrame({"Code": ["1"]}))
