---
name: kr-value-dividend-screener
description: 국내 주식에서 저PER·저PBR·고배당수익률·ROE·배당성향 조건으로 가치/배당주를 스크리닝한다. "배당주 추천", "저평가 우량주 찾기" 요청에 사용. 입력은 펀더멘털 CSV 또는 pykrx.
---

# kr-value-dividend-screener

기본 조건(한국 시장에 맞춰 낮춘 값, 인자로 변경): PER 0~12, PBR ≤1.2, 배당수익률(DPS/종가) ≥3%, ROE(EPS/BPS) ≥8%, 배당성향(DPS/EPS) ≤70%, 시총 ≥1,000억.
점수 = 배당수익률 35 + 저평가 30 + ROE 25 + 배당 비감소 10.

```bash
python scripts/screen_value_dividend.py --csv fundamentals.csv --top 30
python scripts/screen_value_dividend.py --pykrx-date 20261201 --market KOSPI   # KRX_ID/KRX_PW 필요
```
CSV 컬럼: `Code,Name,Close,Marcap,PER,PBR,EPS,BPS,DPS` + 선택 `DPS_1,DPS_2`(직전 1·2년 배당).
배당 이력은 DART(OpenDartReader)나 증권사 자료로 채운다 — 이 스킬은 수집하지 않는다.

## 해석 시 주의
- 저PBR은 **가치함정**(구조적 저성장·지배구조 할인)일 수 있다. 통과 종목은 후보일 뿐이며 사업·재무 질적 검토가 필요하다.
- 일회성 이익으로 EPS가 부풀면 ROE·배당성향이 왜곡된다. 최근 3년 추이를 확인하라.
- 배당소득세·배당락 일정은 별도 확인. 투자 권유가 아니다.
