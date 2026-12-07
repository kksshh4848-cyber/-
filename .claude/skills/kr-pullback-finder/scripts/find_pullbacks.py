#!/usr/bin/env python3
"""상승 후 급반납 눌림목 스캐너 — '3~4일+ 연속 상승 → 1~2일 만에 상승분 절반 이상 반납' 종목을 우선 소개.

정의(종가 기준)
  상승 구간: 종가가 전일보다 오른 날이 run일 연속(run≥3), 마지막 상승일 = 고점 P
  반납: P 다음날(1일) 또는 다다음날(2일)까지 종가가 (고점 − 상승폭 × 50%) 이하
  매수: 신호일 15:00~15:20 (≈종가). 매도: 매수가 +3%. 보유 최대 3일(손절 없음 → 10일 성적도 표시)
대상(사용자 기준 '대형우량주'): 시총 ≥ --min-marcap-jo(기본 20조) 이고 20일 평균 거래대금 ≥ --min-value-eok(기본 1000억)
등급(2025-03~2026-12 백테스트 근거, SKILL.md 참고)
  A: 4일+ 상승 · 반납 50~100% · 상승폭 4%↑
  B: 4일+ 상승 · 반납 40~100% 중 A가 아닌 것 (반납 40~50% 구간 포함, 성적이 낮음)
  C: 3일 상승이거나 100% 넘게 반납(상승분 전부 반납) — 과거 성적이 평범, 참고용
장중 실행 시 오늘 봉을 '잠정' 종가로 계산한다(15:20 전후에 다시 확인할 것).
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
COST_PCT = 0.25  # 왕복 수수료+매도세 가정


def find_events(close: np.ndarray, min_run: int = 3, retr: float = 0.5) -> list[dict]:
    """모든 신호. t=신호일 인덱스, k=고점 후 며칠째, run=연속상승일, gain/retr/drop(%)."""
    c = np.asarray(close, float)
    up = np.r_[False, c[1:] > c[:-1]]
    out = []
    for P in range(min_run, len(c) - 1):
        if not up[P] or up[P + 1]:
            continue
        n = 0
        while P - n >= 1 and up[P - n]:
            n += 1
        if n < min_run:
            continue
        B = P - n
        G = c[P] - c[B]
        for k in (1, 2):
            t = P + k
            if t >= len(c):
                break
            if c[P] - c[t] >= retr * G:
                out.append(dict(t=t, k=k, run=n, peak_i=P, base=float(c[B]), peak=float(c[P]), now=float(c[t]),
                                gain=(c[P] / c[B] - 1) * 100, retr=(c[P] - c[t]) / G * 100, drop=(c[t] / c[P] - 1) * 100))
                break
    return out


def grade(ev: dict, avg_value_eok: float = 0, min_value_eok: float = 0) -> str:
    """A: 4일+·반납 50~100%·상승폭 4%↑ / B: 4일+·반납 40~100% 중 A가 아닌 것(반납 40~50% 포함) / C: 나머지.
    (거래대금은 유니버스 필터로 처리)"""
    if ev["run"] >= 4 and 40 <= ev["retr"] <= 100:
        return "A" if ev["gain"] >= 4 and ev["retr"] >= 50 else "B"
    return "C"


def outcome(df: pd.DataFrame, t: int, tg: float = 0.03, hold: int = 3) -> dict | None:
    """신호일 종가 매수 → 다음날부터 hold일 안에 고가가 +tg 도달하면 익절."""
    h, l, c = (df[x].to_numpy(float) for x in ("High", "Low", "Close"))
    if t + hold >= len(c):
        return None
    e = c[t]
    rng = range(t + 1, t + 1 + hold)
    hd = next((j for j in rng if h[j] >= e * (1 + tg)), None)
    end = hd if hd is not None else rng[-1]
    pnl = tg * 100 - COST_PCT if hd is not None else (c[rng[-1]] / e - 1) * 100 - COST_PCT
    return dict(hit=hd is not None, pnl=pnl, mae=(l[t + 1:end + 1].min() / e - 1) * 100)


def avg_value_eok(df: pd.DataFrame, t: int, n: int = 20) -> float:
    v = (df["Volume"] * df["Close"]).iloc[max(0, t - n + 1):t + 1]
    return float(v.mean() / 1e8)


def backtest(stocks: dict[str, pd.DataFrame], min_value_eok: float, tg: float = 0.03, retr: float = 0.4) -> dict:
    """등급별 과거 성적(입력 종목 전체 풀링). 장중 미완성 봉은 제외하고 계산."""
    rec = []
    for df in stocks.values():
        df = krlib.drop_partial_today(df)
        for ev in find_events(df["Close"].to_numpy(), retr=retr):
            g = grade(ev, avg_value_eok(df, ev["t"]), min_value_eok)
            for hold in (3, 10):
                r = outcome(df, ev["t"], tg, hold)
                if r:
                    rec.append(dict(grade=g, hold=hold, **r))
    d = pd.DataFrame(rec)
    out = {}
    if d.empty:
        return out
    for (g, hold), x in d.groupby(["grade", "hold"]):
        out.setdefault(g, {})[f"{hold}d"] = dict(n=len(x), hit_pct=round(x.hit.mean() * 100, 1),
                                                 ev_pct=round(x.pnl.mean(), 2), mae_pct=round(x.mae.mean(), 1))
    return out


def status(df: pd.DataFrame) -> dict:
    """현재 상태: 연속 상승/하락일, 최근 10일 내 3일+ 상승 구간 대비 반납률."""
    c = df["Close"].to_numpy(float)
    d = np.sign(np.diff(c))
    streak = 0
    for x in d[::-1]:
        if x == 0 or (streak and np.sign(streak) != x):
            break
        streak += int(x)
    out = dict(streak=streak, last_chg_pct=round((c[-1] / c[-2] - 1) * 100, 1))
    up = np.r_[False, c[1:] > c[:-1]]
    for P in range(len(c) - 1, max(len(c) - 11, 1), -1):  # 최근 고점(3일+ 상승 끝)
        if up[P] and (P == len(c) - 1 or not up[P + 1]):
            n = 0
            while P - n >= 1 and up[P - n]:
                n += 1
            if n >= 3:
                G = c[P] - c[P - n]
                out.update(rally_run=n, rally_gain_pct=round(G / c[P - n] * 100, 1), days_since_peak=len(c) - 1 - P,
                           retr_pct=round((c[P] - c[-1]) / G * 100) if G > 0 else 0,
                           half_back=krlib.round_to_tick(c[P] - G * 0.5, "down"))
                break
    return out


def is_partial(df: pd.DataFrame, now: datetime | None = None) -> bool:
    now = now or datetime.now(KST)
    return df.index[-1].date() == now.date() and (now.hour, now.minute) < (15, 40)


def scan(stocks: dict[str, pd.DataFrame], names: dict[str, str], min_value_eok: float = 1000,
         cash: float | None = None, tg: float = 0.03, now: datetime | None = None, recent_days: int = 5,
         retr: float = 0.4) -> dict:
    sig, watch, recent, board = [], [], [], []
    for code, df in stocks.items():
        if len(df) < 30:
            continue
        c = df["Close"].to_numpy(float)
        last = len(c) - 1
        partial = is_partial(df, now)
        val = avg_value_eok(df.iloc[:-1] if partial else df, last - 1 if partial else last)
        base = dict(code=code, name=names.get(code, code), date=str(df.index[-1].date()),
                    provisional=partial, close=float(c[-1]), avg_value_eok=round(val))
        board.append(dict(base, **status(df)))
        all_ev = find_events(c, retr=retr)
        for e in all_ev:  # 최근 며칠 내 지난 신호의 진행 상황
            if last - recent_days <= e["t"] < last:
                mx = float(df["High"].iloc[e["t"] + 1:].max())
                recent.append(dict(base, grade=grade(e, avg_value_eok(df, e["t"]), min_value_eok),
                                   signal_date=str(df.index[e["t"]].date()), run=e["run"], gain_pct=round(e["gain"], 1),
                                   retr_pct=round(e["retr"]), signal_close=e["now"],
                                   hit=mx >= e["now"] * (1 + tg), now_ret_pct=round((c[-1] / e["now"] - 1) * 100, 1)))
        evs = [e for e in all_ev if e["t"] == last]
        if evs:
            e = evs[0]
            g = grade(e, val, min_value_eok)
            buy = krlib.round_to_tick(c[-1], "down")
            sell = krlib.round_to_tick(buy * (1 + tg), "up")
            sig.append(dict(base, grade=g, run=e["run"], k=e["k"], gain_pct=round(e["gain"], 1),
                            retr_pct=round(e["retr"]), drop_pct=round(e["drop"], 1), peak=e["peak"], base_close=e["base"],
                            buy=buy, sell=sell, shares=int(cash // (buy * 1.00015)) if cash else None))
            continue
        # 감시: 4일+ 상승 중이거나, 고점 다음날 반납 35~50% (하루 더 밀리면 신호)
        up = np.r_[False, c[1:] > c[:-1]]
        n = 0
        while last - n >= 1 and up[last - n]:
            n += 1
        if n >= 4:
            watch.append(dict(base, kind=f"{n}일 연속 상승 중", gain_pct=round((c[-1] / c[last - n] - 1) * 100, 1),
                              half_back=krlib.round_to_tick(c[-1] - (c[-1] - c[last - n]) * 0.5, "down")))
            continue
        P = last - 1
        if P >= 1 and up[P] and not up[last]:
            m = 0
            while P - m >= 1 and up[P - m]:
                m += 1
            if m >= 4:
                G = c[P] - c[P - m]
                r = (c[P] - c[last]) / G * 100 if G > 0 else 0
                if 25 <= r < 50:
                    watch.append(dict(base, kind=f"{m}일 상승 후 1일차 반납 {r:.0f}%", gain_pct=round((c[P] / c[P - m] - 1) * 100, 1),
                                      half_back=krlib.round_to_tick(c[P] - G * 0.5, "down")))
    order = {"A": 0, "B": 1, "C": 2}
    sig.sort(key=lambda s: (order[s["grade"]], -s["avg_value_eok"]))
    watch.sort(key=lambda s: -s["avg_value_eok"])
    recent.sort(key=lambda s: s["signal_date"], reverse=True)
    board.sort(key=lambda s: -s["avg_value_eok"])
    return dict(signals=sig, watch=watch, recent=recent, board=board)


def render(res: dict, stats: dict, min_value_eok: float) -> str:
    L = []
    if stats:
        L.append("### 등급별 과거 성적 (입력 종목 풀링, 신호일 종가 매수 → +3%)")
        L.append("등급 | 표본 | 3일 내 도달% | 3일 기대손익% | 3일 평균최대하락% | 10일 내 도달%")
        for g in "ABC":
            if g in stats:
                a, b = stats[g].get("3d", {}), stats[g].get("10d", {})
                L.append(f"{g} | {a.get('n')} | {a.get('hit_pct')} | {a.get('ev_pct')} | {a.get('mae_pct')} | {b.get('hit_pct')}")
        L.append("")
    L.append("### 신호 종목 (A: 4일+·반납50~100%·상승폭4%↑ / B: 4일+·반납40~50% 등 / C: 3일 상승·전부 반납 — 참고)")
    if not res["signals"]:
        L.append("- 오늘 조건을 만족한 종목 없음")
    for s in res["signals"]:
        tag = " (장중 잠정)" if s["provisional"] else ""
        L.append(f"[{s['grade']}] {s['name']} ({s['code']}) {s['date']}{tag}: {s['run']}일 상승 +{s['gain_pct']}% "
                 f"({int(s['base_close']):,}→{int(s['peak']):,}) → {s['k']}일 만에 {s['drop_pct']}% 하락, 상승분 {s['retr_pct']}% 반납 · "
                 f"거래대금 {s['avg_value_eok']:,}억")
        L.append(f"     매수 15:00~15:20 약 {s['buy']:,}원(또는 다음날 시가가 이 가격 이하일 때) → 매도 {s['sell']:,}원(+3%)"
                 + (f" · {s['shares']}주" if s.get("shares") is not None else ""))
    if res.get("recent"):
        L.append("\n### 최근 지난 신호 진행 상황")
        for r in res["recent"]:
            st = "+목표 도달(익절 완료 구간)" if r["hit"] else f"미도달 · 신호일 종가 대비 {r['now_ret_pct']:+}%"
            L.append(f"- [{r['grade']}] {r['name']} ({r['code']}) {r['signal_date']}: {r['run']}일 +{r['gain_pct']}% 후 {r['retr_pct']}% 반납 "
                     f"→ {st}")
    if res.get("board"):
        L.append("\n### 대상 종목 현황 (거래대금 순)")
        L.append("종목 | 종가 | 오늘/최근 등락% | 연속 | 최근 3일+ 상승 구간 | 반납률 | 절반 반납가")
        for b in res["board"]:
            st = f"{abs(b['streak'])}일 {'상승' if b['streak'] > 0 else '하락' if b['streak'] < 0 else '보합'}"
            ral = (f"{b['rally_run']}일 +{b['rally_gain_pct']}% (고점 {b['days_since_peak']}일 전)" if "rally_run" in b else "-")
            L.append(f"{b['name']} | {int(b['close']):,} | {b['last_chg_pct']:+} | {st} | {ral} | "
                     f"{str(b['retr_pct']) + '%' if 'retr_pct' in b else '-'} | {format(b['half_back'], ',') if 'half_back' in b else '-'}")
    if res["watch"]:
        L.append("\n### 감시 목록 (아직 신호 아님 — 4일+ 상승 중이거나 1일차 반납 25~50%)")
        for w in res["watch"]:
            L.append(f"- {w['name']} ({w['code']}): {w['kind']} (+{w['gain_pct']}%) · 절반 반납 가격 ≈ {w['half_back']:,}원 · 거래대금 {w['avg_value_eok']:,}억")
    return "\n".join(L)


def apply_universe(stocks: dict[str, pd.DataFrame], marcap: dict[str, float], min_marcap_jo: float,
                   min_value_eok: float, now: datetime | None = None) -> dict[str, pd.DataFrame]:
    """사용자 기준 대형우량주만: 시총 하한(marcap 없으면 생략) + 20일 평균 거래대금 하한."""
    out = {}
    for t, df in stocks.items():
        if marcap and marcap.get(t, 0) < min_marcap_jo * 1e12:
            continue
        full = df.iloc[:-1] if is_partial(df, now) else df
        if len(full) and avg_value_eok(full, len(full) - 1) < min_value_eok:
            continue
        out[t] = df
    return out


def marcaps(stocks: dict[str, pd.DataFrame]) -> tuple[dict[str, float], dict[str, str]]:
    try:
        u = krlib.list_universe("KRX")
    except Exception as e:
        print(f"[경고] 시가총액 조회 실패 → 시총 필터 생략: {e}", file=sys.stderr)
        return {}, {}
    mc = dict(zip(u["Code"], u["Marcap"]))
    if "Stocks" in u.columns:  # 최신 종가 × 상장주식수로 재계산
        sh = dict(zip(u["Code"], u["Stocks"]))
        for t, df in stocks.items():
            if t in sh and pd.notna(sh[t]):
                mc[t] = float(df["Close"].iloc[-1]) * float(sh[t])
    return mc, dict(zip(u["Code"], u["Name"]))


def load(a) -> tuple[dict[str, pd.DataFrame], dict[str, str]]:
    if a.csv_dir:
        names = krlib.csv_names(a.csv_dir)
        codes = a.tickers or krlib.csv_tickers(a.csv_dir)
        return {t: krlib.load_ohlcv(t, a.start, csv_dir=a.csv_dir) for t in codes}, names
    if a.tickers:
        codes, names = a.tickers, {}
    else:
        u = krlib.list_universe("KRX", min_marcap_won=a.min_marcap_jo * 1e12)
        codes, names = list(u["Code"]), dict(zip(u["Code"], u["Name"]))
    stocks = {}
    for t in codes:
        try:
            stocks[t] = krlib.fetch_ohlcv(t, a.start)
        except Exception as e:  # 개별 종목 실패는 건너뜀
            print(f"[경고] {t} 조회 실패: {e}", file=sys.stderr)
    return stocks, names


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--csv-dir", help="kr-stock-data/fetch.py 로 받은 폴더 (없으면 네트워크 조회)")
    ap.add_argument("--tickers", nargs="*", default=[])
    ap.add_argument("--min-marcap-jo", type=float, default=20, help="대형우량주 시총 하한(조원, 기본 20)")
    ap.add_argument("--min-retr", type=float, default=40, help="신호로 인정할 최소 반납률 %% (기본 40, 50이면 엄격)")
    ap.add_argument("--min-value-eok", type=float, default=1000, help="거래대금 하한(억원, 20일 평균, 기본 1000)")
    ap.add_argument("--start", default="2025-03-01", help="백테스트·조회 시작일")
    ap.add_argument("--cash", type=float, help="예수금(원) → 매수 가능 주수")
    ap.add_argument("--target", type=float, default=3.0, help="익절 %%")
    ap.add_argument("--recent-days", type=int, default=5, help="지난 신호 추적 기간(거래일)")
    ap.add_argument("--no-backtest", action="store_true")
    ap.add_argument("--out")
    a = ap.parse_args()
    stocks, names = load(a)
    mc, nm = marcaps(stocks)
    names = names or nm
    if not a.tickers:
        stocks = apply_universe(stocks, mc, a.min_marcap_jo, a.min_value_eok)
    res = scan(stocks, names, a.min_value_eok, a.cash, a.target / 100, recent_days=a.recent_days, retr=a.min_retr / 100)
    stats = {} if a.no_backtest else backtest(stocks, a.min_value_eok, a.target / 100, a.min_retr / 100)
    print(f"대상: 시총 {a.min_marcap_jo:g}조↑ · 20일 평균 거래대금 {a.min_value_eok:g}억↑ → {len(stocks)}종목 · 기준 {max(df.index[-1] for df in stocks.values()).date() if stocks else '-'}")
    print(render(res, stats, a.min_value_eok))
    if a.out:
        Path(a.out).write_text(json.dumps(dict(result=res, stats=stats), ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    main()
