#!/usr/bin/env python3
"""리스크 기반 포지션 사이징 (국내 주식, 롱 전용).

원본 아이디어: tradermonty/claude-trading-skills position-sizer (MIT) — 한국 시장용으로 재작성.
 - 호가단위(tick) 반올림, 1주 단위, 매매수수료·증권거래세 반영, 종목당 비중 상한.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "kr-stock-data" / "scripts"))
import krlib  # noqa: E402

# 기본값은 가정치이며 증권사·연도별로 다르다. 반드시 본인 조건으로 --commission-pct / --sell-tax-pct 를 지정할 것.
DEFAULT_COMMISSION_PCT = 0.015   # 편도 수수료 % (온라인 증권사 일반 수준 가정)
DEFAULT_SELL_TAX_PCT = 0.20      # 매도 시 증권거래세+농특세 % (세율은 개정되므로 최신 확인 필요)


def size_position(account: float, entry: float, stop: float | None = None, atr: float | None = None,
                  atr_mult: float = 2.0, risk_pct: float = 1.0, max_position_pct: float = 20.0,
                  commission_pct: float = DEFAULT_COMMISSION_PCT, sell_tax_pct: float = DEFAULT_SELL_TAX_PCT,
                  etf: bool = False, cash: float | None = None) -> dict:
    if account <= 0 or entry <= 0:
        raise ValueError("account/entry must be positive")
    if (stop is None) == (atr is None):
        raise ValueError("stop 또는 atr 중 정확히 하나를 지정")
    if not 0 < risk_pct <= 5:
        raise ValueError("risk_pct 는 0 초과 5 이하")
    entry = krlib.round_to_tick(entry, "up", etf)               # 매수는 호가 올림(보수적)
    stop = krlib.round_to_tick(stop if stop is not None else entry - atr_mult * atr, "down", etf)
    if stop <= 0 or stop >= entry:
        raise ValueError("stop 은 0보다 크고 진입가보다 낮아야 함")

    # 1주당 손실 = 가격손실 + 왕복 수수료 + 매도세금 (손절가 기준)
    fee = (entry + stop) * commission_pct / 100
    tax = stop * sell_tax_pct / 100
    risk_per_share = (entry - stop) + fee + tax
    risk_budget = account * risk_pct / 100

    by_risk = math.floor(risk_budget / risk_per_share)
    by_cap = math.floor(account * max_position_pct / 100 / entry)
    by_cash = math.floor(cash / (entry * (1 + commission_pct / 100))) if cash is not None else by_cap
    shares = max(0, min(by_risk, by_cap, by_cash))
    binding = min((("risk", by_risk), ("max_position", by_cap), ("cash", by_cash)), key=lambda x: x[1])[0]

    cost = shares * entry
    return {
        "entry": entry, "stop": stop, "stop_pct": round((entry - stop) / entry * 100, 2),
        "shares": shares, "position_value": cost,
        "position_pct": round(cost / account * 100, 2),
        "risk_per_share": round(risk_per_share, 1),
        "expected_loss_at_stop": round(shares * risk_per_share),
        "expected_loss_pct": round(shares * risk_per_share / account * 100, 3),
        "binding_constraint": binding,
        "limit_down_loss_pct": round(min(krlib.DAILY_LIMIT_PCT, 100) * cost / account, 2),
        "notes": ["갭하락 시 손절가보다 불리하게 체결될 수 있음(일일 가격제한폭 ±30%)",
                  "수수료·세율은 가정치 — 본인 조건으로 재설정"],
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--account", type=float, required=True, help="총 계좌 평가금액(원)")
    ap.add_argument("--entry", type=float, required=True)
    ap.add_argument("--stop", type=float)
    ap.add_argument("--atr", type=float, help="ATR(원); --stop 대신 진입가-ATR×배수를 손절가로 사용")
    ap.add_argument("--atr-mult", type=float, default=2.0)
    ap.add_argument("--risk-pct", type=float, default=1.0, help="1회 거래 최대 손실(계좌 대비 %%)")
    ap.add_argument("--max-position-pct", type=float, default=20.0)
    ap.add_argument("--commission-pct", type=float, default=DEFAULT_COMMISSION_PCT)
    ap.add_argument("--sell-tax-pct", type=float, default=DEFAULT_SELL_TAX_PCT)
    ap.add_argument("--cash", type=float, help="가용 현금(원)")
    ap.add_argument("--etf", action="store_true")
    a = ap.parse_args()
    try:
        r = size_position(a.account, a.entry, a.stop, a.atr, a.atr_mult, a.risk_pct, a.max_position_pct,
                          a.commission_pct, a.sell_tax_pct, a.etf, a.cash)
    except ValueError as e:
        print(f"입력 오류: {e}", file=sys.stderr)
        sys.exit(2)
    print(json.dumps(r, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
