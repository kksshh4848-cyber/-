"""한국 주식 스킬 공통 라이브러리: 호가단위, 데이터 로더(FDR/pykrx/CSV), 지표."""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pandas as pd

# ---- KRX 호가단위 (2023-01 이후 코스피·코스닥 통합, 일반 주식) -------------
# 출처: 한국거래소 호가가격단위 규정. 변경될 수 있으니 거래 전 KRX 공지를 확인할 것.
_TICK_TABLE = [
    (2_000, 1), (5_000, 5), (20_000, 10), (50_000, 50),
    (200_000, 100), (500_000, 500), (math.inf, 1_000),
]
DAILY_LIMIT_PCT = 30.0  # 일일 가격제한폭 ±30% (코스피·코스닥)


def tick_size(price: float, etf: bool = False) -> int:
    if price <= 0:
        raise ValueError("price must be positive")
    if etf:  # ETF/ETN: 2,000원 미만 1원, 이상 5원
        return 1 if price < 2_000 else 5
    for upper, tick in _TICK_TABLE:
        if price < upper:
            return tick
    raise AssertionError


def round_to_tick(price: float, mode: str = "down", etf: bool = False) -> int:
    """호가단위로 반올림. mode: down | up | nearest"""
    t = tick_size(price, etf)
    q = price / t
    n = {"down": math.floor, "up": math.ceil, "nearest": round}[mode](q + (1e-9 if mode == "down" else 0))
    return int(n * t)


# ---- 데이터 로딩 --------------------------------------------------------
OHLCV = ["Open", "High", "Low", "Close", "Volume"]
_KO = {"시가": "Open", "고가": "High", "저가": "Low", "종가": "Close", "거래량": "Volume"}


def normalize_ohlcv(df: pd.DataFrame) -> pd.DataFrame:
    df = df.rename(columns=_KO).copy()
    if "Date" in df.columns:
        df = df.set_index("Date")
    df.index = pd.to_datetime(df.index)
    df = df[~df.index.duplicated()].sort_index()
    missing = [c for c in OHLCV if c not in df.columns]
    if missing:
        raise ValueError(f"missing columns: {missing}")
    df = df[OHLCV].astype(float)
    # 거래정지일 등 가격 0 행 제거
    return df[(df["Close"] > 0) & (df["High"] > 0)]


def fetch_ohlcv(ticker: str, start: str, end: str | None = None, provider: str = "fdr") -> pd.DataFrame:
    """provider: fdr(FinanceDataReader, 로그인 불필요) | pykrx(KRX_ID/KRX_PW 환경변수 필요)"""
    if provider == "fdr":
        import FinanceDataReader as fdr
        return normalize_ohlcv(fdr.DataReader(ticker, start, end))
    if provider == "pykrx":
        from pykrx import stock
        s = start.replace("-", "")
        e = (end or pd.Timestamp.today().strftime("%Y-%m-%d")).replace("-", "")
        return normalize_ohlcv(stock.get_market_ohlcv(s, e, ticker))
    raise ValueError(f"unknown provider {provider}")


def load_ohlcv(ticker: str, start: str, end: str | None = None, provider: str = "fdr",
               csv_dir: str | Path | None = None, cache_dir: str | Path | None = None) -> pd.DataFrame:
    """우선순위: csv_dir(오프라인) → cache_dir(당일 캐시) → 네트워크."""
    if csv_dir:
        p = Path(csv_dir) / f"{ticker}.csv"
        if not p.exists():
            raise FileNotFoundError(p)
        return normalize_ohlcv(pd.read_csv(p))
    cache = Path(cache_dir) / f"{ticker}_{provider}_{pd.Timestamp.today():%Y%m%d}.csv" if cache_dir else None
    if cache and cache.exists():
        return normalize_ohlcv(pd.read_csv(cache))
    df = fetch_ohlcv(ticker, start, end, provider)
    if cache:
        cache.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(cache, index_label="Date")
    return df


def csv_tickers(csv_dir: str | Path) -> list[str]:
    """CSV 폴더의 종목 코드 목록 (지수·'_' 메타파일 제외)."""
    import re  # 6자리 종목코드 형식 파일만 (결과 CSV 등이 섞여도 무시)
    return sorted(p.stem for p in Path(csv_dir).glob("*.csv") if re.fullmatch(r"[0-9A-Z]{6}", p.stem))


def csv_names(csv_dir: str | Path) -> dict[str, str]:
    p = Path(csv_dir) / "_names.csv"
    if not p.exists():
        return {}
    d = pd.read_csv(p, dtype={"Code": str})
    import html  # 캐시 원본에 'KT&amp;G' 처럼 HTML 이스케이프된 이름이 섞여 있음
    return {c: html.unescape(str(n)) for c, n in zip(d["Code"], d["Name"])}


def index_symbol(market: str) -> str:
    return {"KOSPI": "KS11", "KOSDAQ": "KQ11"}[market.upper()]


def list_universe(market: str = "KOSPI", min_marcap_won: float = 0, top_n: int | None = None) -> pd.DataFrame:
    """상장 종목 목록 (Code, Name, Market, Marcap). FinanceDataReader 사용."""
    try:
        import FinanceDataReader as fdr
        df = fdr.StockListing(market.upper())
        # 장 시작 전·장중에는 시총이 빈 스냅샷이 올 수 있음 → 최근 유효일 캐시로 대체
        if pd.to_numeric(df.get("Marcap"), errors="coerce").notna().mean() < 0.9:
            raise ValueError("empty marcap snapshot")
    except Exception:  # FDR 이 http://data.krx.co.kr 접속 실패 시(https 전용 프록시 등) 캐시 직접 조회
        df = _listing_from_cache(market.upper())
    cols = [c for c in ["Code", "Name", "Market", "Marcap", "Stocks"] if c in df.columns]
    df = df[cols].copy()
    import html
    df["Name"] = df["Name"].astype(str).map(html.unescape)
    if "Marcap" in df.columns:
        df = df[df["Marcap"] >= min_marcap_won].sort_values("Marcap", ascending=False)
    # 우선주(코드가 0이 아닌 끝자리)·스팩 제외: 보통주 코드는 끝자리 0
    df = df[df["Code"].str.endswith("0") & ~df["Name"].str.contains("스팩|SPAC", regex=True)]
    return df.head(top_n) if top_n else df


_CACHE_URL = "https://raw.githubusercontent.com/FinanceData/fdr_krx_data_cache/refs/heads/master/data/listing/krx/{d}.csv"


def _listing_from_cache(market: str, max_back_days: int = 10) -> pd.DataFrame:
    """FinanceDataReader 가 쓰는 KRX 일별 시세 캐시(GitHub)에서 가장 최근 유효 일자 목록을 읽는다."""
    mid = {"KOSPI": "STK", "KOSDAQ": "KSQ", "KRX": None}[market]
    for back in range(max_back_days + 1):
        d = (pd.Timestamp.today().normalize() - pd.Timedelta(days=back))
        if d.weekday() >= 5:
            continue
        try:
            df = pd.read_csv(_CACHE_URL.format(d=d.strftime("%Y-%m-%d")), index_col=0, dtype={"Code": str, "MarketId": str})
        except Exception:
            continue
        df["Marcap"] = pd.to_numeric(df["Marcap"], errors="coerce")
        if df["Marcap"].notna().mean() < 0.9:  # 장 시작 전 빈 스냅샷은 건너뜀
            continue
        return df[df["MarketId"] == mid] if mid else df
    raise RuntimeError("KRX 종목 목록을 가져오지 못했습니다 (FDR·캐시 모두 실패)")


def drop_partial_today(df: pd.DataFrame, now=None) -> pd.DataFrame:
    """마지막 봉이 오늘(KST)이고 15:40 이전이면 장중 미완성 봉이므로 제외."""
    from datetime import datetime, timedelta, timezone
    now = now or datetime.now(timezone(timedelta(hours=9)))
    if len(df) and df.index[-1].date() == now.date() and (now.hour, now.minute) < (15, 40):
        return df.iloc[:-1]
    return df


# ---- 지표 ---------------------------------------------------------------
def sma(s: pd.Series, n: int) -> pd.Series:
    return s.rolling(n).mean()


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    pc = df["Close"].shift()
    tr = pd.concat([df["High"] - df["Low"], (df["High"] - pc).abs(), (df["Low"] - pc).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False).mean()


def pct_rank_return(close: pd.Series, bench: pd.Series, n: int = 126) -> float:
    """벤치마크 대비 n일 초과수익률(%p). 데이터 부족 시 NaN."""
    c, b = close.align(bench, join="inner")
    if len(c) <= n:
        return float("nan")
    return float((c.iloc[-1] / c.iloc[-1 - n] - b.iloc[-1] / b.iloc[-1 - n]) * 100)
