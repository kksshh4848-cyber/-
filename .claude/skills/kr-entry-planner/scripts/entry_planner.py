#!/usr/bin/env python3
"""내일 매수 계획 (2~3일 보유, +2~3% 익절) — 직전 이틀 흐름별 확률로 매수 방식·가격·목표를 고른다.

규칙 시뮬레이션(일봉, 기본 3거래일 보유):
  open+3   : 시가 매수 → 3일 내 +3% 도달 시 매도, 미도달 시 3일째 종가 정리
  open+2   : 시가 매수, 목표 +2%
  lim2+2   : 전일종가 -2% 지정가(체결 시 min(시가, 지정가)) → 목표 +2%
  lim2+3   : 전일종가 -2% 지정가 → 목표 +3%
  lim3+2   : 전일종가 -3% 지정가 → 목표 +2%
지정가 체결일은 고가·저가 순서를 알 수 없어 '종가 ≥ 목표'일 때만 당일 도달로 인정(보수적).
경로: 직행상승 / 하락후반등(-3%↓ 후 도달) / 상승후재하락(+1.5%↑ 닿고 미도달·손실) / 계속하락 / 보합.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "kr-stock-data" / "scripts"))
import krlib  # noqa: E402

KST = timezone(timedelta(hours=9))
RULES = {  # name: (kind, limit_drop, target)
    "open+3": ("open", None, 0.03),
    "open+2": ("open", None, 0.02),
    "lim2+2": ("limit", 0.02, 0.02),
    "lim2+3": ("limit", 0.02, 0.03),
    "lim3+2": ("limit", 0.03, 0.02),
}
RULE_KO = {"open+3": "시가 매수 → +3%", "open+2": "시가 매수 → +2%", "lim2+2": "전일종가 -2% 지정가 → +2%",
           "lim2+3": "전일종가 -2% 지정가 → +3%", "lim3+2": "전일종가 -3% 지정가 → +2%"}
PATHS = ["직행상승", "하락후반등", "상승후재하락", "계속하락", "보합"]


def state_of(c_prev2: float, c_prev1: float, c_last: float) -> str:
    """직전 이틀 흐름: (전전일→전일, 전일→기준일) 종가 방향. 보합은 하락으로 취급."""
    return ("↑" if c_prev1 > c_prev2 else "↓") + ("↑" if c_last > c_prev1 else "↓")


def simulate(df: pd.DataFrame, rule: str, hold: int = 3, cost_pct: float = 0.25) -> pd.DataFrame:
    kind, k, tg = RULES[rule]
    o, h, l, c = (df[x].to_numpy(float) for x in ("Open", "High", "Low", "Close"))
    rec = []
    for i in range(2, len(df) - hold + 1):
        if i < 3:
            continue
        st = state_of(c[i - 3], c[i - 2], c[i - 1])  # 매수일 기준 직전 이틀 흐름
        if kind == "open":
            e = o[i]
            hd = next((j for j in range(hold) if h[i + j] >= e * (1 + tg)), None)
        else:
            lim = c[i - 1] * (1 - k)
            if l[i] > lim:
                rec.append(dict(i=i, state=st, filled=False))
                continue
            e = min(o[i], lim)
            hd = 0 if c[i] >= e * (1 + tg) else next((j for j in range(1, hold) if h[i + j] >= e * (1 + tg)), None)
        seg = l[i:i + (hd + 1 if hd is not None else hold)]
        mae = seg.min() / e - 1
        mfe = h[i:i + hold].max() / e - 1
        end = c[i + hold - 1] / e - 1
        if hd is not None:
            path = "직행상승" if mae > -0.03 else "하락후반등"
        elif end < 0:
            path = "상승후재하락" if mfe >= 0.015 else "계속하락"
        else:
            path = "보합"
        pnl = tg * 100 - cost_pct if hd is not None else end * 100 - cost_pct
        rec.append(dict(i=i, state=st, filled=True, hit=hd is not None, pnl=pnl, mae=mae * 100, path=path))
    return pd.DataFrame(rec)


def summarize(sim: pd.DataFrame, state: str | None = None) -> dict:
    s = sim if state is None else sim[sim.state == state]
    f = s[s.filled] if len(s) else s
    if len(f) == 0:
        return dict(attempts=len(s), fill_pct=0.0, n=0, hit_pct=float("nan"), ev_pct=float("nan"), mae_pct=float("nan"), paths={})
    paths = f.path.value_counts(normalize=True).reindex(PATHS, fill_value=0) * 100
    return dict(attempts=len(s), fill_pct=round(len(f) / len(s) * 100, 1), n=int(len(f)),
                hit_pct=round(float(f.hit.mean() * 100), 1), ev_pct=round(float(f.pnl.mean()), 2),
                mae_pct=round(float(f.mae.mean()), 1), paths={k: round(float(v), 0) for k, v in paths.items()})


def is_today_partial(df: pd.DataFrame, now: datetime | None = None) -> bool:
    now = now or datetime.now(KST)
    return df.index[-1].date() == now.date() and (now.hour, now.minute) < (15, 40)


def order_prices(rule: str, ref_close: float, etf: bool = False) -> dict:
    kind, k, tg = RULES[rule]
    if kind == "open":
        ex_sell = krlib.round_to_tick(ref_close * (1 + tg), "up", etf)
        return dict(buy=f"09:00~09:30 시가가 {int(ref_close):,}원(기준가) 이하일 때 매수", buy_price=int(ref_close),
                    sell=f"매수가 × {1 + tg:.2f} (호가 올림). 예) 기준가 매수 시 {ex_sell:,}원", sell_price=ex_sell)
    buy = krlib.round_to_tick(ref_close * (1 - k), "down", etf)
    sell = krlib.round_to_tick(buy * (1 + tg), "up", etf)
    return dict(buy=f"{buy:,}원 지정가 (기준가 -{int(k * 100)}%)", buy_price=buy, sell=f"{sell:,}원 (+{int(tg * 100)}%)", sell_price=sell)


def choose(sim_by_rule: dict[str, pd.DataFrame], state: str, min_n: int = 30, min_hit: float = 55.0) -> tuple[str | None, dict]:
    table = {r: summarize(s, state) for r, s in sim_by_rule.items()}
    ok = {r: t for r, t in table.items() if t["n"] >= min_n and t["hit_pct"] >= min_hit}
    best = max(ok, key=lambda r: ok[r]["ev_pct"]) if ok else None
    return best, table


def plan_one(df: pd.DataFrame, name: str, cash: float | None = None, hold: int = 3, now: datetime | None = None,
             force_closed: bool = False) -> dict:
    partial = (not force_closed) and is_today_partial(df, now)
    live = df.iloc[-1] if partial else None
    hist = df.iloc[:-1] if partial else df
    sims = {r: simulate(hist, r, hold) for r in RULES}
    c = hist["Close"].to_numpy(float)
    scenarios = []
    if partial:  # 오늘 종가 미확정 → 오늘 상승/하락 마감 두 경우
        base = state_of(c[-3], c[-2], c[-1])[1]  # 전일 방향
        for today_dir, label in (("↑", "오늘 상승 마감 시"), ("↓", "오늘 하락 마감 시")):
            scenarios.append((label, base + today_dir, float(live["Close"])))
    else:
        scenarios.append(("확정", state_of(c[-3], c[-2], c[-1]), float(c[-1])))
    out = dict(name=name, asof=str(hist.index[-1].date()), partial_today=partial,
               live_price=None if live is None else float(live["Close"]),
               overall={r: summarize(s) for r, s in sims.items()}, scenarios=[])
    v = hist["Volume"] * hist["Close"]  # 추정 거래대금
    if len(v) >= 21:
        out["avg_value_eok"] = round(float(v.iloc[-20:].mean() / 1e8))
        out["last_value_ratio"] = round(float(v.iloc[-1] / v.iloc[-21:-1].mean()), 2)
    for label, st, ref in scenarios:
        best, table = choose(sims, st)
        sc = dict(label=label, state=st, ref_close=ref, table=table, best=best)
        if best and table[best]["ev_pct"] > 0:
            sc["verdict"] = "매수 후보"
        elif best:
            sc["verdict"] = "관망(기대손익 ≤ 0)"
        else:
            sc["verdict"] = "관망(조건 충족 규칙 없음)"
        if best:
            op = order_prices(best, ref)
            sc["orders"] = op
            if cash:
                sc["shares"] = int(cash // (op["buy_price"] * 1.00015))
        out["scenarios"].append(sc)
    return out


TIMING = [
    "09:00~09:30 : 시가가 기준가(전일종가) 이하로 출발하면 매수. 시가 +2% 이상 갭상승은 추격 금지",
    "10:30 판단 : 아침 저점을 깨고 계속 밀리면 '하락일' → 15:00~15:20 저점권 매수로 전환(하락일 저점은 오후)",
    "11:00~14:30 : 신규 매수 금지 (당일 +3% 도달 확률 26% → 8%로 급감)",
    "체결 즉시 매도 지정가 등록. 지정가는 당일 유효 → 다음 날 아침 재등록 또는 기간주문",
]


def render(p: dict) -> str:
    L = [f"## {p['name']}  (기준일 {p['asof']}{' · 오늘 장중 ' + format(int(p['live_price']), ',') + '원' if p['partial_today'] else ''})"]
    if "avg_value_eok" in p:
        r = p["last_value_ratio"]
        warn = " ⚠ 거래폭증 → 다음날 시가매수 보류 권장(백테스트 최악 구간)" if r >= 2.5 else ""
        L.append(f"거래대금(추정) 20일 평균 {p['avg_value_eok']:,}억 · 기준일 거래 {r}배{warn}")
    for sc in p["scenarios"]:
        L.append(f"[{sc['label']}] 직전 흐름 {sc['state']} → {sc['verdict']}")
        L.append("  규칙 | 체결% | 표본 | +목표 도달% | 기대손익% | 평균최대하락%")
        for r, t in sc["table"].items():
            mark = " ◀" if r == sc["best"] else ""
            L.append(f"  {RULE_KO[r]} | {t['fill_pct']} | {t['n']} | {t['hit_pct']} | {t['ev_pct']} | {t['mae_pct']}{mark}")
        if sc.get("best"):
            t = sc["table"][sc["best"]]
            L.append(f"  경로 확률: " + ", ".join(f"{k} {int(v)}%" for k, v in t["paths"].items()))
            L.append(f"  매수: {sc['orders']['buy']}")
            L.append(f"  매도: {sc['orders']['sell']}" + (f"  · 수량 {sc['shares']}주" if "shares" in sc else ""))
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tickers", nargs="+", required=True)
    ap.add_argument("--csv-dir", help="오프라인 CSV 폴더 (없으면 네이버에서 수집)")
    ap.add_argument("--start", default="2025-01-01", help="통계 시작일 (길수록 표본↑)")
    ap.add_argument("--cash", type=float, help="가용 현금(원) → 수량 계산")
    ap.add_argument("--hold", type=int, default=3)
    ap.add_argument("--closed", action="store_true", help="마지막 봉을 확정 종가로 취급")
    ap.add_argument("--out")
    a = ap.parse_args()
    names = krlib.csv_names(a.csv_dir) if a.csv_dir else {}
    if not names:
        try:
            u = krlib.list_universe("KRX")
            names = dict(zip(u["Code"], u["Name"]))
        except Exception:
            names = {}
    res = []
    for t in a.tickers:
        try:
            df = krlib.load_ohlcv(t, a.start, csv_dir=a.csv_dir)
            if len(df) < 120:
                print(f"[건너뜀] {t}: 데이터 {len(df)}일 (<120)")
                continue
            p = plan_one(df, f"{names.get(t, t)} ({t})", a.cash, a.hold, force_closed=a.closed)
            res.append(p)
            print(render(p) + "\n")
        except Exception as e:
            print(f"[오류] {t}: {e}")
    print("### 매수 시각 가이드")
    for line in TIMING:
        print("- " + line)
    if a.out:
        Path(a.out).write_text(json.dumps(res, ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    main()
