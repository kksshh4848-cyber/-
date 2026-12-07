# 한국 주식 Claude Code 스킬 (kr-*)

[tradermonty/claude-trading-skills](https://github.com/tradermonty/claude-trading-skills)(MIT)의 핵심 스킬 개념을
한국 시장(KOSPI/KOSDAQ)용으로 재작성했습니다. 미국 데이터 API(FMP/FINVIZ) 의존성은 없습니다. 출처: `THIRD_PARTY_NOTICES.md`

| 스킬 | 역할 | 원본 대응 |
|---|---|---|
| `kr-stock-data` | FDR/pykrx/CSV 로더, 호가단위, 지표 | — |
| `kr-position-sizer` | 리스크 기반 수량(호가·수수료·세금·비중 상한) | position-sizer |
| `kr-vcp-screener` | 트렌드 템플릿 + VCP 수축 + 돌파 상태 | vcp-screener |
| `kr-value-dividend-screener` | PER·PBR·배당·ROE·배당성향 | value-dividend-screener |
| `kr-market-regime` | 지수 추세·시장 폭·분배일 → 0~100 | market-breadth / top-detector / exposure-coach |
| `kr-volatility-ranker` | 거래대금(기본)·장중 출렁임 큰 우량대형주 순위 | — (신규) |
| `kr-pullback-finder` | 4일+ 상승 후 1~2일 내 상승분 절반↑ 반납한 눌림목 우선 소개(A/B/C) | — (신규) |
| `kr-entry-planner` | 2일 흐름별 확률로 내일 매수 시간·매수가·매도가·수량 계획 | — (신규) |
| `kr-risk-gate` | 손실 한도·연패 쿨다운·매매 전 체크리스트 | drawdown-circuit-breaker / pre-trade-discipline-gate |

## 현재 단타 원칙 (2026-12-07 기준)
- 대상: **거래량(거래대금)이 높은 대형우량주** — 시총 20조원↑, 1개월 평균 거래대금 1,000억원↑ (10~20조 '어중간한' 종목 제외)
- 익절 +3%(최대 7%), 손실 매도 안 함, 2~3일 보유. 전날 거래 폭증(20일 평균 2.5배↑) 종목은 다음날 매수 보류
- **우선 소개**: 3~4일+ 연속 상승 후 1~2일 안에 상승분 절반 이상 반납한 종목 (백테스트상 4일+ 상승·반납 50~100%가 핵심)

권장 흐름: `kr-market-regime` → `kr-pullback-finder` / `kr-volatility-ranker` → `kr-entry-planner` / `kr-vcp-screener`/`kr-value-dividend-screener` → `kr-position-sizer` → `kr-risk-gate`

## 설치/실행
```bash
pip install -r .claude/skills/kr-stock-data/requirements.txt
python .claude/skills/kr-stock-data/scripts/fetch.py --universe KOSPI --top 150 --start 2024-01-01 --out data/ --with-index
python -m pytest .claude/skills -q          # 단위 테스트 39개(합성 데이터)
```

## 검증 상태 (2026-12-03)
- ✅ 단위 테스트 43개 통과(합성 데이터)
- ✅ **실데이터 검증**: 코스피 시총 상위 150종목 + 코스피·코스닥 지수 수집 성공(실패 0) → 시장국면·VCP·변동성순위 실행 확인
  - 변동성 순위는 거래소 일별 캐시로 수작업 계산한 결과와 상위 종목 일치
- ⚠ 가치·배당 스크리너의 pykrx 경로는 KRX 계정(`KRX_ID`/`KRX_PW`) 필요 → 미검증. CSV 입력 경로만 검증됨
- ⚠ FinanceDataReader 종목목록은 `http://data.krx.co.kr` 를 쓴다. 차단되면 GitHub 캐시로 자동 우회
- ❌ VCP·시장국면 임계값은 경험값이며 한국 시장 백테스트 전. 투자 권유 아님
- ⚠ 세율·수수료 기본값은 가정치
