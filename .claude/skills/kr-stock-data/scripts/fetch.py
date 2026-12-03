#!/usr/bin/env python3
"""종목/지수 OHLCV를 CSV로 저장. 다른 kr-* 스킬의 --csv-dir 입력으로 쓴다.

예) python fetch.py --tickers 005930 000660 --start 2024-01-01 --out data/
    python fetch.py --universe KOSPI --top 100 --start 2024-01-01 --out data/ --with-index
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import krlib  # noqa: E402
import pandas as pd  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tickers", nargs="*", default=[])
    ap.add_argument("--universe", choices=["KOSPI", "KOSDAQ"])
    ap.add_argument("--top", type=int, default=100, help="시총 상위 N개")
    ap.add_argument("--start", required=True)
    ap.add_argument("--end")
    ap.add_argument("--provider", default="fdr", choices=["fdr", "pykrx"])
    ap.add_argument("--with-index", action="store_true", help="KS11, KQ11 지수도 저장")
    ap.add_argument("--out", default="data")
    a = ap.parse_args()

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    tickers = list(a.tickers)
    if a.universe:
        u = krlib.list_universe(a.universe, top_n=a.top)
        tickers += u["Code"].tolist()
        names = out / "_names.csv"   # 종목명 매핑(스크리너 출력용). '_' 로 시작하는 파일은 시세로 취급하지 않음
        old = pd.read_csv(names, dtype={"Code": str}) if names.exists() else pd.DataFrame(columns=["Code", "Name"])
        pd.concat([old, u[["Code", "Name"]]]).drop_duplicates("Code", keep="last").to_csv(names, index=False)
    if a.with_index:
        tickers += ["KS11", "KQ11"]
    ok, fail = 0, []
    for t in dict.fromkeys(tickers):
        try:
            krlib.fetch_ohlcv(t, a.start, a.end, a.provider).to_csv(out / f"{t}.csv", index_label="Date")
            ok += 1
        except Exception as e:  # 개별 종목 실패는 건너뛰고 보고
            fail.append((t, str(e)[:80]))
    print(f"saved {ok}, failed {len(fail)}")
    for t, e in fail:
        print(f"  FAIL {t}: {e}")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
