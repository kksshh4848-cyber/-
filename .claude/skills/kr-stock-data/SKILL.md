---
name: kr-stock-data
description: 한국 주식(코스피·코스닥) 일봉 OHLCV·지수·종목 목록을 CSV로 수집하고 호가단위 계산 등 공통 함수를 제공한다. 다른 kr-* 스킬(VCP, 시장국면, 포지션사이저)의 입력 데이터가 필요할 때, 또는 국내 종목 시세/호가단위를 조회할 때 사용.
---

# kr-stock-data — 국내 주식 데이터 계층

## 데이터 소스 (확인된 사실 기준)
| 소스 | 용도 | 비고 |
|---|---|---|
| FinanceDataReader (`fdr`) | 일봉, 지수(KS11/KQ11), 종목 목록(Code/Name/Market/Marcap) | 로그인 불필요, **기본값** |
| pykrx ≥1.2 | KRX 시세·PER/PBR/DPS | **`KRX_ID`, `KRX_PW` 환경변수(KRX 데이터포털 계정) 필요** — 없으면 로그인 실패 메시지 출력 |
| OpenDartReader | 재무제표·공시(분기 실적, 배당 이력) | DART API 키 필요(opendart.fss.or.kr 무료 발급) |

⚠ 클라우드 샌드박스는 KRX·DART·네이버 접속이 차단될 수 있다. 그 경우 **로컬에서 `fetch.py`로 CSV를 만든 뒤 업로드**하고 다른 스킬은 `--csv-dir`로 실행한다.

## 사용
```bash
pip install -r requirements.txt
python scripts/fetch.py --universe KOSPI --top 100 --start 2024-01-01 --out data/ --with-index
python scripts/fetch.py --tickers 005930 000660 --start 2024-01-01 --out data/
```
CSV 형식: `Date,Open,High,Low,Close,Volume` (한글 컬럼 시가/고가/저가/종가/거래량도 자동 인식).

## 공통 함수 (`scripts/krlib.py`)
- `tick_size(price, etf=False)` / `round_to_tick(price, "down|up|nearest")` — 2023년 통합 호가단위(1·5·10·50·100·500·1,000원), ETF는 1·5원
- `load_ohlcv(ticker, start, csv_dir=, cache_dir=)`, `list_universe("KOSPI", top_n=)` (우선주·스팩 제외)
- `sma`, `atr`, `pct_rank_return`(지수 대비 초과수익)

## 주의
- 수정주가 여부는 소스마다 다르다. 장기 백테스트 전에 액면분할·배당 반영 여부를 확인할 것.
- 호가단위·가격제한폭(±30%)은 제도 변경 가능 → 거래 전 KRX 공지 확인.
