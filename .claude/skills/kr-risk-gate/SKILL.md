---
name: kr-risk-gate
description: 신규 매수 전 규율을 점검한다. 일/주/월 실현손실 한도, 연패 쿨다운, 계획·손절 유무, 1회 리스크·비중 한도, 보복매매 의심을 검사해 ALLOW/WARN/BLOCK을 낸다. "지금 사도 돼?", "오늘 매매 멈춰야 해?", 손익 기록 요청에 사용.
---

# kr-risk-gate

```bash
python scripts/risk_gate.py --ledger ~/risk_ledger.json record --pnl -850000 --ticker 005930      # 청산 손익 기록
python scripts/risk_gate.py --ledger ~/risk_ledger.json check --account 100000000 \
    --has-plan --has-stop --risk-pct 1 --position-pct 15 --regime-score 62 --ticker 000660
```
종료코드: ALLOW/WARN=0, **BLOCK=3**. 판단 기록은 같은 장부 파일에 누적된다.

기본 한도(`DEFAULTS`, 코드에서 조정): 일 −2% / 주 −5% / 월 −8%, 3연패 후 1일 쿨다운, 1회 리스크 ≤1.5%, 종목 비중 ≤25%, 직전 손절 후 30분 내 재진입은 보복매매 의심.
경고는 한도의 70% 도달 시.

한도 수치는 **일반적 관행 기반 기본값**이지 검증된 최적값이 아니다. 본인 전략·계좌 규모에 맞게 바꿔라. 장부는 사용자가 기록한 값만 반영한다(증권사 연동 없음). 주문은 실행하지 않는다.
