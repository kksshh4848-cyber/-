#!/usr/bin/env python3
"""국내 주식 VCP(변동성 수축 패턴) 스크리너 — 가격/거래량만 사용, API 키 불필요.

원본 아이디어: tradermonty/claude-trading-skills vcp-screener (MIT) — KRX 유니버스·코스피/코스닥 지수 기준으로 재작성.
단계: (1) 미너비니 트렌드 템플릿 8조건 → (2) 지그재그로 수축 구간 검출 → (3) 거래량 건조·피벗 근접도 → 점수화
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "kr-stock-data" / "scripts"))
import krlib  # noqa: E402


def zigzag(high: np.ndarray, low: np.ndarray, threshold: float = 0.05):
    """고점/저점 교대 피벗 [(idx, price, 'H'|'L')]. 반대 방향으로 threshold 이상 되돌릴 때 확정."""
    piv, trend = [], 0
    hi_i = lo_i = 0
    for i in range(1, len(high)):
        if trend >= 0 and high[i] >= high[hi_i]:
            hi_i = i
        if trend <= 0 and low[i] <= low[lo_i]:
            lo_i = i
        if trend >= 0 and low[i] <= high[hi_i] * (1 - threshold) and hi_i < i:
            piv.append((hi_i, high[hi_i], "H")); trend = -1; lo_i = i
        elif trend <= 0 and high[i] >= low[lo_i] * (1 + threshold) and lo_i < i:
            piv.append((lo_i, low[lo_i], "L")); trend = 1; hi_i = i
    return piv


def trend_template(df: pd.DataFrame, bench: pd.Series | None) -> dict:
    c = df["Close"]
    s50, s150, s200 = krlib.sma(c, 50), krlib.sma(c, 150), krlib.sma(c, 200)
    hi52, lo52 = df["High"].iloc[-252:].max(), df["Low"].iloc[-252:].min()
    last = c.iloc[-1]
    rs = krlib.pct_rank_return(c, bench, 126) if bench is not None else float("nan")
    checks = {
        "종가>150·200일선": last > s150.iloc[-1] and last > s200.iloc[-1],
        "150일선>200일선": s150.iloc[-1] > s200.iloc[-1],
        "200일선 1개월 상승": s200.iloc[-1] > s200.iloc[-22],
        "50일선>150·200일선": s50.iloc[-1] > s150.iloc[-1] > s200.iloc[-1],
        "종가>50일선": last > s50.iloc[-1],
        "52주 저점 대비 +30%↑": last >= lo52 * 1.30,
        "52주 고점 대비 -25%이내": last >= hi52 * 0.75,
        "6개월 상대강도>0(지수 대비)": (rs > 0) if not np.isnan(rs) else False,
    }
    return {"checks": checks, "passed": sum(checks.values()), "rs_excess_pct": None if np.isnan(rs) else round(rs, 1)}


def analyze(df: pd.DataFrame, bench: pd.Series | None = None, lookback: int = 120, threshold: float = 0.05) -> dict | None:
    if len(df) < 260:
        return None
    tt = trend_template(df, bench)
    w = df.iloc[-lookback:]
    piv = zigzag(w["High"].values, w["Low"].values, threshold)
    # 고점→저점 쌍을 수축 구간으로 사용
    depths = [(piv[i][1] - piv[i + 1][1]) / piv[i][1] for i in range(len(piv) - 1)
              if piv[i][2] == "H" and piv[i + 1][2] == "L"]
    depths = depths[-4:]
    contracting = len(depths) >= 2 and all(depths[i] < depths[i - 1] for i in range(1, len(depths)))
    last_depth = depths[-1] if depths else None

    peaks = [p for p in piv if p[2] == "H"]
    troughs = [p for p in piv if p[2] == "L"]
    pivot = float(peaks[-1][1]) if peaks else float(w["High"].max())
    # 마지막 피벗 이후 현재 진행 중인 고점이 있으면 반영
    if peaks and w["High"].values[peaks[-1][0]:].max() > pivot:
        pivot = float(w["High"].values[peaks[-1][0]:].max())
    base_low = float(troughs[-1][1]) if troughs else float(w["Low"].min())
    last = float(df["Close"].iloc[-1])
    dist = (last / pivot - 1) * 100

    vol50 = df["Volume"].iloc[-50:].mean()
    vol10 = df["Volume"].iloc[-10:].mean()
    dryup = vol50 > 0 and vol10 < vol50 * 0.8
    vol_ratio = df["Volume"].iloc[-1] / vol50 if vol50 > 0 else 0

    if -2.0 <= dist <= 5.0 and last >= pivot * 0.999 and vol_ratio >= 1.4:
        state = "돌파"
    elif -4.0 <= dist < 0:
        state = "돌파직전"
    elif dist < -4.0:
        state = "베이스형성중"
    else:
        state = "과열(피벗 +5%초과)"

    valid = tt["passed"] >= 7 and contracting and (last_depth or 1) <= 0.12
    score = (tt["passed"] / 8 * 40) + (25 if contracting else 0) + (10 if (last_depth or 1) <= 0.08 else 5 if (last_depth or 1) <= 0.12 else 0) \
        + (10 if dryup else 0) + (15 if state in ("돌파", "돌파직전") else 5 if state == "베이스형성중" else 0)
    entry = krlib.round_to_tick(pivot * 1.001, "up")
    stop = krlib.round_to_tick(base_low * 0.99, "down")
    return {
        "valid_vcp": bool(valid), "score": round(float(score), 1), "state": state,
        "trend_passed": int(tt["passed"]), "trend_checks": {k: bool(v) for k, v in tt["checks"].items()},
        "rs_excess_pct": tt["rs_excess_pct"], "contractions_pct": [round(float(d) * 100, 1) for d in depths],
        "volume_dryup": bool(dryup), "volume_ratio_today": round(float(vol_ratio), 2),
        "close": int(last), "pivot": int(pivot), "dist_to_pivot_pct": round(dist, 2),
        "suggested_entry": int(entry), "suggested_stop": int(stop),
        "stop_pct": round(float(entry - stop) / entry * 100, 1) if entry > stop else None,
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--csv-dir", help="fetch.py 로 저장한 CSV 폴더 (오프라인). 지수는 KS11.csv/KQ11.csv")
    ap.add_argument("--universe", choices=["KOSPI", "KOSDAQ"], help="온라인: 시총 상위 N 종목")
    ap.add_argument("--top", type=int, default=100)
    ap.add_argument("--tickers", nargs="*")
    ap.add_argument("--benchmark", default="KS11", help="KS11(코스피) | KQ11(코스닥)")
    ap.add_argument("--min-score", type=float, default=60)
    ap.add_argument("--strict", action="store_true", help="valid_vcp 만 출력")
    ap.add_argument("--out", help="결과 JSON 경로")
    a = ap.parse_args()

    start = (date.today() - timedelta(days=600)).isoformat()
    names = {}
    if a.tickers:
        tickers = a.tickers
    elif a.universe:
        u = krlib.list_universe(a.universe, top_n=a.top)
        tickers, names = u["Code"].tolist(), dict(zip(u["Code"], u["Name"]))
    elif a.csv_dir:
        tickers = [p.stem for p in Path(a.csv_dir).glob("*.csv") if p.stem not in ("KS11", "KQ11")]
    else:
        ap.error("--csv-dir, --universe, --tickers 중 하나 필요")
    try:
        bench = krlib.load_ohlcv(a.benchmark, start, csv_dir=a.csv_dir)["Close"]
    except Exception as e:
        print(f"[경고] 벤치마크 로드 실패 → 상대강도 조건 미충족 처리: {e}", file=sys.stderr)
        bench = None

    res, skipped = [], 0
    for t in tickers:
        try:
            r = analyze(krlib.load_ohlcv(t, start, csv_dir=a.csv_dir), bench)
        except Exception:
            r = None
        if r is None:
            skipped += 1
            continue
        r.update(ticker=t, name=names.get(t, ""))
        if r["score"] >= a.min_score and (r["valid_vcp"] or not a.strict):
            res.append(r)
    res.sort(key=lambda x: -x["score"])
    print(f"분석 {len(tickers) - skipped} / 데이터부족·오류 {skipped} / 통과 {len(res)}")
    print("순위 | 종목 | 점수 | 상태 | 수축(%) | 피벗 | 괴리% | 진입/손절")
    for i, r in enumerate(res, 1):
        print(f"{i} | {r['ticker']} {r['name']} | {r['score']} | {r['state']}{'' if r['valid_vcp'] else '(약식)'} | "
              f"{r['contractions_pct']} | {r['pivot']:,} | {r['dist_to_pivot_pct']} | {r['suggested_entry']:,}/{r['suggested_stop']:,}")
    if a.out:
        Path(a.out).write_text(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
