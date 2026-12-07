#!/usr/bin/env python3
"""거래 활발·변동성 큰 우량대형주 순위 — 단타(+3% 익절) 종목 고르기용.

필터: 시가총액 하한(기본 10조원), 평균 거래대금 하한(--min-value-eok).
정렬(--sort): value=평균 거래대금(기본, 2026-12 사용자 원칙 '거래량 높은 우량대형주'),
              range=평균 장중 출렁임 (고가-저가)/전일종가, turnover=회전율.
거래대금은 일봉 거래량×종가로 추정(실제 체결대금과 다소 차이).
경고: 한 달 -15% 이하 '하락중', +40% 이상 '이슈급등', 갭 -8% 이하 '큰갭하락', 최근 5일 거래대금 급감 '거래식음',
      마지막 날 거래대금이 20일 평균의 2.5배 이상 '거래폭증'(뉴스성 → 다음날 매수 보류).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "kr-stock-data" / "scripts"))
import krlib  # noqa: E402


def metrics(df: pd.DataFrame, days: int = 21, shares: float | None = None) -> dict | None:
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
        "avg_value_eok": round(float((w["Volume"] * w["Close"]).mean() / 1e8)),   # 추정 평균 거래대금(억원)
        "value_5d_ratio": round(float((w["Volume"] * w["Close"]).iloc[-5:].mean() / (w["Volume"] * w["Close"]).mean()), 2),
        "last_value_ratio": round(float(df["Volume"].iloc[-1] * df["Close"].iloc[-1]
                                        / (df["Volume"] * df["Close"]).iloc[-21:-1].mean()), 2),  # 마지막날 / 직전 20일 평균
        "turnover_pct": round(float(w["Volume"].mean() / shares * 100), 2) if shares else None,  # 일평균 회전율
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
    if m.get("last_value_ratio", 1) >= 2.5:
        f.append("거래폭증")   # 백테스트상 다음날 시가매수 성적 최악(평균최대하락 -5.3%) → 하루 쉬기
    if m.get("value_5d_ratio", 1) < 0.6:
        f.append("거래식음")
    return f


SORT_KEYS = {"value": "avg_value_eok", "range": "avg_intraday_range_pct", "turnover": "turnover_pct"}


def rank(stocks: dict[str, pd.DataFrame], marcap: dict[str, float], min_marcap_won: float = 10e12,
         days: int = 21, exclude_flags: tuple[str, ...] = (), sort: str = "range", min_value_eok: float = 0,
         shares: dict[str, float] | None = None) -> list[dict]:
    out = []
    for code, df in stocks.items():
        if marcap and marcap.get(code, 0) < min_marcap_won:
            continue
        m = metrics(df, days, (shares or {}).get(code))
        if m is None or m["avg_value_eok"] < min_value_eok:
            continue
        m.update(code=code, marcap_jo=round(marcap.get(code, 0) / 1e12, 1), flags=flags(m))
        if not set(m["flags"]) & set(exclude_flags):
            out.append(m)
    key = SORT_KEYS[sort]
    out = sorted(out, key=lambda x: -(x[key] if x[key] is not None else -1))
    vr = sorted(o["avg_value_eok"] for o in out)
    for o in out:  # 거래대금 백분위(대상 종목 내) — 상위 몇 %인지
        o["value_pctile"] = round(sum(v <= o["avg_value_eok"] for v in vr) / len(vr) * 100)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--csv-dir", required=True, help="kr-stock-data/fetch.py --universe 로 받은 폴더")
    ap.add_argument("--days", type=int, default=21, help="기간(거래일). 21≈1개월")
    ap.add_argument("--min-marcap-jo", type=float, default=20, help="대형우량주 시총 하한(조원, 기본 20)")
    ap.add_argument("--top", type=int, default=10)
    ap.add_argument("--exclude", nargs="*", default=[], help="제외할 경고: 하락중 이슈급등 큰갭하락 거래식음 거래폭증")
    ap.add_argument("--sort", choices=list(SORT_KEYS), default="value", help="정렬 기준 (기본 거래대금)")
    ap.add_argument("--min-value-eok", type=float, default=1000, help="평균 거래대금 하한(억원, 기본 1000)")
    ap.add_argument("--min-range", type=float, default=0, help="평균 장중 출렁임 하한(%%). 예: 3 → +3%% 익절 가능한 종목만")
    ap.add_argument("--max-price", type=float, help="종가 상한(원). 예수금으로 1주도 못 사는 종목 제외")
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
    stocks = {t: krlib.drop_partial_today(krlib.normalize_ohlcv(pd.read_csv(Path(a.csv_dir) / f"{t}.csv")))
              for t in krlib.csv_tickers(a.csv_dir)}
    # 목록의 시총은 하루 늦을 수 있음 → 최신 종가 × 상장주식수로 재계산 (급등락일 경계 종목 누락 방지)
    for t, df in stocks.items():
        if t in shares and pd.notna(shares[t]):
            marcap[t] = float(df["Close"].iloc[-1]) * float(shares[t])
    res = rank(stocks, marcap, a.min_marcap_jo * 1e12, a.days, tuple(a.exclude), a.sort, a.min_value_eok, shares)
    res = [r for r in res if r["avg_intraday_range_pct"] >= a.min_range and (not a.max_price or r["close"] <= a.max_price)]
    last = max(df.index[-1] for df in stocks.values()).date() if stocks else "-"
    print(f"기준일 {last} · 최근 {a.days}거래일 · 시총 {a.min_marcap_jo}조원↑ · 거래대금 {a.min_value_eok:g}억↑ · "
          f"정렬 {a.sort} · 대상 {len(res)}종목")
    print("순위 | 종목 | 시총(조) | 종가 | 거래대금(억) | 회전율% | 5일/월 거래 | 장중출렁임% | +3%도달일 | 기간수익률% | 최대갭하락% | 경고")
    for i, r in enumerate(res[:a.top], 1):
        print(f"{i} | {names.get(r['code'], r['code'])} | {r['marcap_jo']} | {r['close']:,} | {r['avg_value_eok']:,} | "
              f"{r['turnover_pct'] if r['turnover_pct'] is not None else '-'} | {r['value_5d_ratio']} | {r['avg_intraday_range_pct']} | "
              f"{r['days_high_up_3pct']}/{r['days']} | {r['period_return_pct']} | {r['worst_gap_down_pct']} | {','.join(r['flags']) or '-'}")
    if a.out:
        Path(a.out).write_text(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
