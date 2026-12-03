#!/usr/bin/env python3
"""변동성 큰 우량주 순위 — '장중 +3~7% 익절' 매매용.

순위 기준: 최근 N거래일 평균 장중 출렁임 = (고가-저가)/전일종가.
우량주 필터: 시가총액 하한(기본 10조원). 경고: 한 달 -15% 이하 '하락중', +40% 이상 '이슈급등'.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "kr-stock-data" / "scripts"))
import krlib  # noqa: E402


def metrics(df: pd.DataFrame, days: int = 21) -> dict | None:
    if len(df) < days + 1:
        return None
    prev = df["Close"].shift()
    w = df.iloc[-days:]
    p = prev.iloc[-days:]
    rng = (w["High"] - w["Low"]) / p * 100
    up = (w["High"] / p - 1) * 100
    gap = (w["Open"] / p - 1) * 100
    return {
        "close": int(w["Close"].iloc[-1]),
        "avg_intraday_range_pct": round(float(rng.mean()), 2),
        "days_high_up_3pct": int((up >= 3).sum()),   # 장중 고가가 전일종가 +3% 이상 간 날
        "days_high_up_5pct": int((up >= 5).sum()),
        "worst_gap_down_pct": round(float(gap.min()), 1),
        "period_return_pct": round(float((w["Close"].iloc[-1] / p.iloc[0] - 1) * 100), 1),
        "period_high_low_pct": round(float((w["High"].max() / w["Low"].min() - 1) * 100), 1),
        "days": days,
    }


def flags(m: dict) -> list[str]:
    f = []
    if m["period_return_pct"] <= -15:
        f.append("하락중")
    if m["period_return_pct"] >= 40:
        f.append("이슈급등")
    if m["worst_gap_down_pct"] <= -8:
        f.append("큰갭하락")
    return f


def rank(stocks: dict[str, pd.DataFrame], marcap: dict[str, float], min_marcap_won: float = 10e12,
         days: int = 21, exclude_flags: tuple[str, ...] = ()) -> list[dict]:
    out = []
    for code, df in stocks.items():
        if marcap and marcap.get(code, 0) < min_marcap_won:
            continue
        m = metrics(df, days)
        if m is None:
            continue
        m.update(code=code, marcap_jo=round(marcap.get(code, 0) / 1e12, 1), flags=flags(m))
        if not set(m["flags"]) & set(exclude_flags):
            out.append(m)
    return sorted(out, key=lambda x: -x["avg_intraday_range_pct"])


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--csv-dir", required=True, help="kr-stock-data/fetch.py --universe 로 받은 폴더")
    ap.add_argument("--days", type=int, default=21, help="기간(거래일). 21≈1개월")
    ap.add_argument("--min-marcap-jo", type=float, default=10, help="우량주 시총 하한(조원)")
    ap.add_argument("--top", type=int, default=10)
    ap.add_argument("--exclude", nargs="*", default=[], help="제외할 경고: 하락중 이슈급등 큰갭하락")
    ap.add_argument("--out")
    a = ap.parse_args()
    names = krlib.csv_names(a.csv_dir)
    try:
        u = krlib.list_universe("KRX")
        marcap = dict(zip(u["Code"], u["Marcap"]))
        shares = dict(zip(u["Code"], u["Stocks"])) if "Stocks" in u.columns else {}
    except Exception as e:
        print(f"[경고] 시가총액 조회 실패 → 시총 필터 미적용: {e}", file=sys.stderr)
        marcap, shares = {}, {}
    stocks = {t: krlib.normalize_ohlcv(pd.read_csv(Path(a.csv_dir) / f"{t}.csv")) for t in krlib.csv_tickers(a.csv_dir)}
    # 목록의 시총은 하루 늦을 수 있음 → 최신 종가 × 상장주식수로 재계산 (급등락일 경계 종목 누락 방지)
    for t, df in stocks.items():
        if t in shares and pd.notna(shares[t]):
            marcap[t] = float(df["Close"].iloc[-1]) * float(shares[t])
    res = rank(stocks, marcap, a.min_marcap_jo * 1e12, a.days, tuple(a.exclude))
    print(f"기간 최근 {a.days}거래일 · 시총 {a.min_marcap_jo}조원 이상 · 대상 {len(res)}종목")
    print("순위 | 종목 | 시총(조) | 종가 | 장중출렁임% | +3%도달일 | +5%도달일 | 기간수익률% | 최대갭하락% | 경고")
    for i, r in enumerate(res[:a.top], 1):
        print(f"{i} | {names.get(r['code'], r['code'])} | {r['marcap_jo']} | {r['close']:,} | {r['avg_intraday_range_pct']} | "
              f"{r['days_high_up_3pct']}/{r['days']} | {r['days_high_up_5pct']}/{r['days']} | {r['period_return_pct']} | "
              f"{r['worst_gap_down_pct']} | {','.join(r['flags']) or '-'}")
    if a.out:
        Path(a.out).write_text(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
