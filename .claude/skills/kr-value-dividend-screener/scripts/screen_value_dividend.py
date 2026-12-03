#!/usr/bin/env python3
"""국내 가치·배당 스크리너 (PER/PBR/배당수익률/ROE/배당성향).

원본 아이디어: tradermonty/claude-trading-skills value-dividend-screener (MIT) — 한국 시장 기준값으로 재작성.
입력: 펀더멘털 CSV (Code,Name,Close,Marcap,PER,PBR,EPS,BPS,DPS[,DPS_1,DPS_2]) 또는 --pykrx-date (KRX 로그인 필요).
 DPS_1, DPS_2 = 직전 1·2년 주당배당금(선택, DART/증권사 자료로 채움) → 배당 비감소 여부 판단.
"""
from __future__ import annotations

import argparse
import sys

import numpy as np
import pandas as pd

REQ = ["Code", "Close", "PER", "PBR", "EPS", "BPS", "DPS"]


def load_pykrx(date: str, market: str = "ALL") -> pd.DataFrame:
    """KRX_ID / KRX_PW 환경변수 필요 (pykrx 1.2+). 날짜 형식 YYYYMMDD."""
    from pykrx import stock
    f = stock.get_market_fundamental(date, market=market)[["BPS", "PER", "PBR", "EPS", "DPS"]]
    c = stock.get_market_cap(date, market=market)[["종가", "시가총액"]].rename(columns={"종가": "Close", "시가총액": "Marcap"})
    df = f.join(c).reset_index().rename(columns={"티커": "Code", "index": "Code"})
    df["Name"] = df["Code"].map(stock.get_market_ticker_name)
    return df


def screen(df: pd.DataFrame, max_per=12.0, max_pbr=1.2, min_yield=3.0, min_roe=8.0, max_payout=70.0,
           min_marcap=1e11, require_dps_nondecreasing=False) -> pd.DataFrame:
    miss = [c for c in REQ if c not in df.columns]
    if miss:
        raise ValueError(f"필수 컬럼 없음: {miss}")
    d = df.copy()
    for c in ["Close", "PER", "PBR", "EPS", "BPS", "DPS", "Marcap", "DPS_1", "DPS_2"]:
        if c in d:
            d[c] = pd.to_numeric(d[c], errors="coerce")
    d["Yield"] = d["DPS"] / d["Close"] * 100
    d["ROE"] = np.where(d["BPS"] > 0, d["EPS"] / d["BPS"] * 100, np.nan)
    d["Payout"] = np.where(d["EPS"] > 0, d["DPS"] / d["EPS"] * 100, np.nan)
    if {"DPS_1", "DPS_2"} <= set(d.columns):
        d["DPS_nondecreasing"] = (d["DPS"] >= d["DPS_1"]) & (d["DPS_1"] >= d["DPS_2"]) & (d["DPS_2"] > 0)
    else:
        d["DPS_nondecreasing"] = np.nan

    m = (d["PER"] > 0) & (d["PER"] <= max_per) & (d["PBR"] > 0) & (d["PBR"] <= max_pbr) \
        & (d["Yield"] >= min_yield) & (d["ROE"] >= min_roe) & (d["Payout"] <= max_payout)
    if "Marcap" in d:
        m &= d["Marcap"] >= min_marcap
    if require_dps_nondecreasing:
        m &= d["DPS_nondecreasing"] == True  # noqa: E712
    r = d[m].copy()
    # 점수: 수익률(35) + 저평가 PER/PBR(30) + ROE(25) + 배당 지속성(10)
    r["Score"] = (np.clip(r["Yield"] / 8, 0, 1) * 35
                  + (np.clip(1 - r["PER"] / max_per, 0, 1) * 0.5 + np.clip(1 - r["PBR"] / max_pbr, 0, 1) * 0.5) * 30
                  + np.clip(r["ROE"] / 20, 0, 1) * 25
                  + r["DPS_nondecreasing"].fillna(False).astype(float) * 10).round(1)
    return r.sort_values("Score", ascending=False)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--csv")
    ap.add_argument("--pykrx-date", help="YYYYMMDD")
    ap.add_argument("--market", default="ALL", choices=["ALL", "KOSPI", "KOSDAQ"])
    ap.add_argument("--max-per", type=float, default=12.0)
    ap.add_argument("--max-pbr", type=float, default=1.2)
    ap.add_argument("--min-yield", type=float, default=3.0)
    ap.add_argument("--min-roe", type=float, default=8.0)
    ap.add_argument("--max-payout", type=float, default=70.0)
    ap.add_argument("--min-marcap-eok", type=float, default=1000, help="최소 시총(억원)")
    ap.add_argument("--require-dps-nondecreasing", action="store_true")
    ap.add_argument("--top", type=int, default=30)
    ap.add_argument("--out", help="결과 CSV")
    a = ap.parse_args()
    if a.csv:
        df = pd.read_csv(a.csv, dtype={"Code": str})
    elif a.pykrx_date:
        df = load_pykrx(a.pykrx_date, a.market)
    else:
        ap.error("--csv 또는 --pykrx-date 필요")
    r = screen(df, a.max_per, a.max_pbr, a.min_yield, a.min_roe, a.max_payout, a.min_marcap_eok * 1e8,
               a.require_dps_nondecreasing)
    cols = [c for c in ["Code", "Name", "Close", "PER", "PBR", "Yield", "ROE", "Payout", "DPS_nondecreasing", "Score"] if c in r]
    print(f"입력 {len(df)}종목 → 통과 {len(r)}종목")
    print(r[cols].head(a.top).round(2).to_string(index=False))
    if a.out:
        r.to_csv(a.out, index=False)


if __name__ == "__main__":
    main()
