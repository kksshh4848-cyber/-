#!/usr/bin/env python3
"""매매 전 규율 게이트: 일/주/월 손실 한도, 연패 쿨다운, 사전 체크리스트 → ALLOW / WARN / BLOCK.

원본 아이디어: tradermonty drawdown-circuit-breaker + pre-trade-discipline-gate (MIT) 통합·재작성.
실현손익 장부는 로컬 JSON 한 파일(외부 API 불필요). 이 도구는 조언용이며 주문을 실행하지 않는다.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

DEFAULTS = dict(daily_loss_pct=2.0, weekly_loss_pct=5.0, monthly_loss_pct=8.0, max_consecutive_losses=3,
                cooldown_days=1, max_risk_per_trade_pct=1.5, max_position_pct=25.0, revenge_minutes=30)


def load(path: Path) -> dict:
    return json.loads(path.read_text()) if path.exists() else {"trades": [], "decisions": []}


def save(path: Path, state: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, ensure_ascii=False, indent=1))


def _pnl(trades, pred) -> float:
    return sum(t["pnl"] for t in trades if pred(date.fromisoformat(t["date"])))


def evaluate(state: dict, account: float, today: date, plan: dict, rules: dict | None = None) -> dict:
    """plan: {has_plan, has_stop, risk_pct, position_pct, minutes_since_last_loss(optional), regime_score(optional)}"""
    r = {**DEFAULTS, **(rules or {})}
    trades = sorted(state["trades"], key=lambda t: (t["date"], t.get("time", "")))
    block, warn = [], []

    day = _pnl(trades, lambda d: d == today)
    week = _pnl(trades, lambda d: d.isocalendar()[:2] == today.isocalendar()[:2])
    month = _pnl(trades, lambda d: (d.year, d.month) == (today.year, today.month))
    for label, v, lim in (("일", day, r["daily_loss_pct"]), ("주", week, r["weekly_loss_pct"]), ("월", month, r["monthly_loss_pct"])):
        pct = v / account * 100
        if pct <= -lim:
            block.append(f"{label}간 실현손실 {pct:.2f}% ≤ -{lim}% 한도 도달")
        elif pct <= -lim * 0.7:
            warn.append(f"{label}간 실현손실 {pct:.2f}% (한도 -{lim}%의 70% 초과)")

    streak, last_loss = 0, None
    for t in reversed(trades):
        if t["pnl"] < 0:
            streak += 1
            last_loss = last_loss or date.fromisoformat(t["date"])
        else:
            break
    if streak >= r["max_consecutive_losses"] and last_loss is not None:
        until = last_loss + timedelta(days=r["cooldown_days"])
        if today <= until:
            block.append(f"{streak}연패 쿨다운 중 ({until.isoformat()}까지)")
        else:
            warn.append(f"{streak}연패 이력 — 쿨다운 종료, 비중 축소 권장")

    if not plan.get("has_plan"):
        block.append("매매 계획(진입 근거·목표) 없음")
    if not plan.get("has_stop"):
        block.append("손절가 미설정")
    if plan.get("risk_pct", 0) > r["max_risk_per_trade_pct"]:
        block.append(f"1회 리스크 {plan['risk_pct']}% > 한도 {r['max_risk_per_trade_pct']}%")
    if plan.get("position_pct", 0) > r["max_position_pct"]:
        block.append(f"종목 비중 {plan['position_pct']}% > 한도 {r['max_position_pct']}%")
    m = plan.get("minutes_since_last_loss")
    if m is not None and m < r["revenge_minutes"]:
        block.append(f"직전 손절 {m}분 경과 — 보복매매 의심(<{r['revenge_minutes']}분)")
    rs = plan.get("regime_score")
    if rs is not None and rs < 35:
        warn.append(f"시장 국면 점수 {rs} (약세) — 신규 진입 비중 최소화")

    decision = "BLOCK" if block else "WARN" if warn else "ALLOW"
    return {"decision": decision, "block_reasons": block, "warnings": warn,
            "realized_pct": {"day": round(day / account * 100, 2), "week": round(week / account * 100, 2), "month": round(month / account * 100, 2)},
            "consecutive_losses": streak}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--ledger", default="risk_ledger.json")
    sub = ap.add_subparsers(dest="cmd", required=True)
    rec = sub.add_parser("record", help="청산된 거래 손익 기록")
    rec.add_argument("--pnl", type=float, required=True, help="실현손익(원, 수수료·세금 포함)")
    rec.add_argument("--ticker", default="")
    rec.add_argument("--date", default=date.today().isoformat())
    rec.add_argument("--time", default=datetime.now().strftime("%H:%M"))
    chk = sub.add_parser("check", help="신규 진입 전 점검")
    chk.add_argument("--account", type=float, required=True)
    chk.add_argument("--date", default=date.today().isoformat())
    chk.add_argument("--has-plan", action="store_true")
    chk.add_argument("--has-stop", action="store_true")
    chk.add_argument("--risk-pct", type=float, default=0)
    chk.add_argument("--position-pct", type=float, default=0)
    chk.add_argument("--minutes-since-last-loss", type=int)
    chk.add_argument("--regime-score", type=float)
    chk.add_argument("--ticker", default="")
    a = ap.parse_args()
    path = Path(a.ledger)
    st = load(path)
    if a.cmd == "record":
        st["trades"].append({"date": a.date, "time": a.time, "ticker": a.ticker, "pnl": a.pnl})
        save(path, st)
        print(f"기록됨: {a.date} {a.ticker} {a.pnl:,.0f}원 (총 {len(st['trades'])}건)")
        return
    plan = dict(has_plan=a.has_plan, has_stop=a.has_stop, risk_pct=a.risk_pct, position_pct=a.position_pct,
                minutes_since_last_loss=a.minutes_since_last_loss, regime_score=a.regime_score)
    res = evaluate(st, a.account, date.fromisoformat(a.date), plan)
    st["decisions"].append({"date": a.date, "ticker": a.ticker, "decision": res["decision"], "reasons": res["block_reasons"] + res["warnings"]})
    save(path, st)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    sys.exit({"ALLOW": 0, "WARN": 0, "BLOCK": 3}[res["decision"]])


if __name__ == "__main__":
    main()
