---
name: kr-position-sizer
description: 국내 주식 롱 포지션의 매수 수량을 계산한다. 손절폭/ATR 기반 리스크 %, 종목 비중 상한, 가용현금, 호가단위 반올림, 수수료·매도세금을 반영. "몇 주 사야 해", "손절 -5%면 비중", "1% 룰" 같은 질문에 사용.
---

# kr-position-sizer

공식: `수량 = min(계좌×리스크% ÷ 1주당손실, 계좌×최대비중% ÷ 진입가, 가용현금 ÷ 진입가)` (1주 단위 내림)
1주당 손실 = (진입가−손절가) + 왕복 수수료 + 손절가 기준 매도세금.

```bash
python scripts/position_sizer.py --account 100000000 --entry 70100 --stop 66500 --risk-pct 1
python scripts/position_sizer.py --account 50000000 --entry 50000 --atr 1500 --atr-mult 2 --max-position-pct 15
```
- 진입가는 호가 **올림**, 손절가는 호가 **내림**(보수적). ETF는 `--etf`.
- 출력의 `binding_constraint`(risk/max_position/cash)로 무엇이 수량을 제한했는지 알 수 있다.
- `limit_down_loss_pct`: 하한가(−30%) 직행 시 계좌 손실률 — 갭 리스크 점검용.
- **세율·수수료 기본값은 가정치**(수수료 0.015%, 매도세 0.20%). 세율은 개정되므로 본인 증권사·최신 세율로 `--commission-pct`, `--sell-tax-pct`를 지정하라.
- 손절이 호가 단위·갭 때문에 정확히 체결된다는 보장은 없다.
