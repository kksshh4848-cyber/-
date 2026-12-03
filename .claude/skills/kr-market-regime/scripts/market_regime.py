#!/usr/bin/env python3
"""국내 시장 국면 점수(0~100): 지수 추세 + 시장 폭(breadth) + 신고가/신저가 + 분배일.

원본 아이디어: tradermonty market-breadth-analyzer / market-top-detector / exposure-coach (MIT) 요약·재작성.
입력: fetch.py 로 저장한 CSV 폴더(지수 KS11/KQ11 + 종목들). 점수는 경험적 휴리스틱이며 백테스트로 검증된 값이 아님.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "kr-stock-data" / "scripts"))
import krlib  # noqa: E402


def distribution_days(idx: pd.DataFrame, window: int = 25) -> int:
    """최근 window 거래일 중 지수 -0.2% 이하 하락 + 전일보다 거래량 증가한 날."""
    r = idx["Close"].pct_change()
    d = (r <= -0.002) & (idx["Volume"] > idx["Volume"].shift())
    return int(d.iloc[-window:].sum())


def breadth(stocks: dict[str, pd.DataFrame]) -> dict:
    a50 = a200 = n50 = n200 = hi = lo = n = 0
    for df in stocks.values():
        if len(df) < 60:
            continue
        c = df["Close"]
        n += 1
        n50 += 1
        a50 += c.iloc[-1] > c.rolling(50).mean().iloc[-1]
        if len(df) >= 200:
            n200 += 1
            a200 += c.iloc[-1] > c.rolling(200).mean().iloc[-1]
        w = df.iloc[-252:]
        hi += c.iloc[-1] >= w["High"].max() * 0.98   # 52주 고점 2% 이내
        lo += c.iloc[-1] <= w["Low"].min() * 1.02    # 52주 저점 2% 이내
    return {"n": n, "pct_above_50": a50 / n50 * 100 if n50 else np.nan,
            "pct_above_200": a200 / n200 * 100 if n200 else np.nan,
            "pct_near_high": hi / n * 100 if n else np.nan, "pct_near_low": lo / n * 100 if n else np.nan}


def _regime_band(score: float) -> tuple[int, int, str]:
    if score >= 75:
        return 80, 100, "공격(강세)"
    if score >= 55:
        return 50, 80, "중립-우호"
    if score >= 35:
        return 20, 50, "방어(약세 조짐)"
    return 0, 20, "현금 우선(약세)"


def score_regime(idx: pd.DataFrame, stocks: dict[str, pd.DataFrame]) -> dict:
    c = idx["Close"]
    s50, s200 = c.rolling(50).mean(), c.rolling(200).mean()
    trend = [c.iloc[-1] > s50.iloc[-1], c.iloc[-1] > s200.iloc[-1], s50.iloc[-1] > s200.iloc[-1], s200.iloc[-1] > s200.iloc[-22]]
    b = breadth(stocks)
    dd = distribution_days(idx)
    parts = {
        "지수추세(30)": sum(trend) / 4 * 30,
        "50일선위 비율(20)": np.clip(b["pct_above_50"] / 70, 0, 1) * 20 if b["n"] else 0,
        "200일선위 비율(15)": np.clip(b["pct_above_200"] / 70, 0, 1) * 15 if b["n"] else 0,
        "신고가-신저가(15)": np.clip((b["pct_near_high"] - b["pct_near_low"] + 10) / 30, 0, 1) * 15 if b["n"] else 0,
        "분배일(20)": np.clip(1 - dd / 6, 0, 1) * 20,
    }
    score = float(np.nansum(list(parts.values())))
    lo_exp, hi_exp, label = _regime_band(score)
    exposure = (lo_exp, hi_exp)
    return {"score": round(score, 1), "regime": label, "suggested_equity_exposure_pct": list(exposure),
            "index_trend_checks": [bool(x) for x in trend], "distribution_days_25d": dd,
            "breadth": {k: (None if (isinstance(v, float) and np.isnan(v)) else round(float(v), 1)) for k, v in b.items()},
            "components": {k: round(float(v), 1) for k, v in parts.items()},
            "caveat": "휴리스틱 점수. 단독 매매 신호로 사용 금지."}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--csv-dir", required=True)
    ap.add_argument("--index", default="KS11")
    ap.add_argument("--out")
    a = ap.parse_args()
    d = Path(a.csv_dir)
    idx = krlib.normalize_ohlcv(pd.read_csv(d / f"{a.index}.csv"))
    stocks = {p.stem: krlib.normalize_ohlcv(pd.read_csv(p)) for p in d.glob("*.csv") if p.stem not in ("KS11", "KQ11")}
    r = score_regime(idx, stocks)
    print(json.dumps(r, ensure_ascii=False, indent=2))
    if a.out:
        Path(a.out).write_text(json.dumps(r, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
