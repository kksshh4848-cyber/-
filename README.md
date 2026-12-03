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
| `kr-risk-gate` | 손실 한도·연패 쿨다운·매매 전 체크리스트 | drawdown-circuit-breaker / pre-trade-discipline-gate |

권장 흐름: `kr-market-regime` → `kr-vcp-screener`/`kr-value-dividend-screener` → `kr-position-sizer` → `kr-risk-gate`

## 설치/실행
```bash
pip install -r .claude/skills/kr-stock-data/requirements.txt
python .claude/skills/kr-stock-data/scripts/fetch.py --universe KOSPI --top 150 --start 2024-01-01 --out data/ --with-index
python -m pytest .claude/skills -q          # 단위 테스트 39개(합성 데이터)
```

## 검증 상태 (중요)
- ✅ 계산 로직·CLI: 합성 데이터 단위 테스트 + CSV 입력 end-to-end 실행 확인
- ❌ **실데이터 미검증**: 개발 환경에서 KRX·DART·네이버 접속이 차단되어 FDR/pykrx 호출은 실행해보지 못했다. 로컬에서 첫 실행 시 `fetch.py`부터 확인할 것
- ❌ 임계값(VCP·시장국면 점수 등)은 경험값이며 한국 시장 백테스트 전. 투자 권유 아님
- ⚠ pykrx 1.2+ 는 KRX 계정(`KRX_ID`/`KRX_PW`) 필요. 세율·수수료 기본값은 가정치
