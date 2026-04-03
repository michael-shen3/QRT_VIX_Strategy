import io
import json
from datetime import datetime, timedelta

import numpy as np
import pandas as pd
import requests
import yfinance as yf

from utils.path_info import data_path

# ── Russell 3000 universe fetcher ─────────────────────────────────────────────
# Source: iShares IWV ETF holdings (publicly available, ~2,980 US equity names)
_IWV_HOLDINGS_URL = (
    "https://www.ishares.com/us/products/239714/ishares-russell-3000-etf"
    "/1467271812596.ajax?fileType=csv&fileName=IWV_holdings&dataType=fund"
)
_UNIVERSE_CACHE_FILE = data_path / "russell3000_universe.json"
_UNIVERSE_CACHE_AGE_DAYS = 30   # refresh once a month

# Exchange label → RIC suffix (US equities)
_EXCHANGE_TO_RIC_SUFFIX = {
    "NASDAQ":                       ".OQ",
    "New York Stock Exchange Inc.": ".N",
    "NYSE Arca":                    ".P",
    "NYSE American LLC":            ".A",
}

# Tickers that need a non-standard RIC translation
_SPECIAL_RIC = {
    "BRK.B": "BRKb.N",
    "BRK.A": "BRKa.N",
}


def fetch_russell3000_universe() -> list[str]:
    """
    Return the Russell 3000 as a list of RIC codes.
    Downloads iShares IWV holdings and caches the result for 30 days.
    """
    # Return from disk cache if still fresh
    if _UNIVERSE_CACHE_FILE.exists():
        try:
            with _UNIVERSE_CACHE_FILE.open("r") as f:
                cached = json.load(f)
            age = (datetime.now() - datetime.fromisoformat(cached["date"])).days
            if age <= _UNIVERSE_CACHE_AGE_DAYS:
                print(f"[Universe] Using cached Russell 3000 ({len(cached['rics'])} tickers, {age}d old)")
                return cached["rics"]
        except Exception:
            pass

    print("[Universe] Downloading Russell 3000 constituents from iShares ...")
    rics = _download_iwv_rics()

    with _UNIVERSE_CACHE_FILE.open("w") as f:
        json.dump({"date": datetime.now().isoformat(), "rics": rics}, f)

    print(f"[Universe] Cached {len(rics)} tickers to {_UNIVERSE_CACHE_FILE}")
    return rics


def _download_iwv_rics() -> list[str]:
    """Download IWV holdings CSV and convert to RIC codes."""
    headers = {"User-Agent": "Mozilla/5.0"}
    resp = requests.get(_IWV_HOLDINGS_URL, headers=headers, timeout=30)
    resp.raise_for_status()

    # iShares CSVs have metadata rows before the actual header; find the real header
    raw = resp.text
    lines = raw.splitlines()
    header_idx = next(
        (i for i, line in enumerate(lines) if line.startswith("Ticker,")), None
    )
    if header_idx is None:
        raise ValueError("Could not find header row in IWV holdings CSV")

    csv_text = "\n".join(lines[header_idx:])
    df = pd.read_csv(io.StringIO(csv_text))

    # Keep equity holdings with a valid ticker and exchange
    df = df[df["Asset Class"] == "Equity"].dropna(subset=["Ticker", "Exchange"])
    df["Ticker"] = df["Ticker"].str.strip()
    df["Exchange"] = df["Exchange"].str.strip()

    rics = []
    for _, row in df.iterrows():
        ticker   = row["Ticker"]
        exchange = row["Exchange"]

        if ticker in _SPECIAL_RIC:
            rics.append(_SPECIAL_RIC[ticker])
            continue

        suffix = _EXCHANGE_TO_RIC_SUFFIX.get(exchange, ".N")   # default to NYSE
        rics.append(f"{ticker}{suffix}")

    return rics

MARKET_TICKER = "^GSPC"   # S&P 500 (AMER benchmark)
VIX_TICKER = "^VIX"

FUNDAMENTALS_CACHE_FILE = data_path / "fundamentals_cache.json"
CACHE_MAX_AGE_DAYS = 7

# Strategy parameter defaults
DEFAULT_LOOKBACK_DAYS = 400
DEFAULT_BETA_WINDOW = 250
DEFAULT_VOL_WINDOW = 30
DEFAULT_TOP_VOL_COUNT = 100
DEFAULT_BOTTOM_VOL_COUNT = 100
DEFAULT_TOTAL_NOTIONAL = 5_000_000   # USD
DEFAULT_TOP_VOL_FRACTION = 0.70      # 70% budget for high-vol long/short bucket
DEFAULT_FUNDAMENTAL_PERCENTILE = 0.30
DEFAULT_TECHNICAL_PERCENTILE = 0.30


# ── Entry point ───────────────────────────────────────────────────────────────

def strategy_development(strategy_cfg: dict) -> pd.DataFrame:
    """
    Main entry point. Returns a DataFrame with columns:
        internal_code | currency | target_notional
    """
    return _my_strategy(strategy_cfg)


# ── Strategy orchestration ────────────────────────────────────────────────────

def _my_strategy(strategy_cfg: dict) -> pd.DataFrame:
    """
    Multi-factor long/short equity strategy.

    Signals are computed on beta-adjusted excess returns (r_A - beta_A * r_M):
      - V_A  : volatility score  = 30d vol / VIX  (higher → more volatile)
      - F_A  : fundamental score (P/E, D/E, FCF yield)
      - T_A  : technical score   (position within recent 5d/10d range;
                                  positive → near high, negative → near low)

    Universe split by V_A:
      Top-100  (70% of GMV) → long-short:
          LONG  if top-30% F_A  AND  bottom-30% T_A < 0  (good company at a dip)
          SHORT if bot-30% F_A  AND  top-30%    T_A > 0  (bad company at a peak)
      Bot-100  (30% of GMV) → long-only:
          LONG  if top-30% F_A  (stable quality stocks)

    Allocation: equal weight within each leg.
    """
    # ── Config ────────────────────────────────────────────────────────────────
    universe      = strategy_cfg.get("universe") or fetch_russell3000_universe()
    lookback_days = strategy_cfg.get("lookback_days",           DEFAULT_LOOKBACK_DAYS)
    beta_window   = strategy_cfg.get("beta_window",             DEFAULT_BETA_WINDOW)
    vol_window    = strategy_cfg.get("vol_window",              DEFAULT_VOL_WINDOW)
    top_vol_count = strategy_cfg.get("top_vol_count",           DEFAULT_TOP_VOL_COUNT)
    bot_vol_count = strategy_cfg.get("bottom_vol_count",        DEFAULT_BOTTOM_VOL_COUNT)
    total_notional= strategy_cfg.get("total_notional",          DEFAULT_TOTAL_NOTIONAL)
    top_vol_frac  = strategy_cfg.get("top_vol_fraction",        DEFAULT_TOP_VOL_FRACTION)
    fund_pct      = strategy_cfg.get("fundamental_percentile",  DEFAULT_FUNDAMENTAL_PERCENTILE)
    tech_pct      = strategy_cfg.get("technical_percentile",    DEFAULT_TECHNICAL_PERCENTILE)

    print(f"[Strategy] Universe: {len(universe)} tickers")

    # ── RIC ↔ yfinance ticker maps ────────────────────────────────────────────
    yf_tickers    = [_ric_to_yf(r) for r in universe]
    ric_to_yf_map = dict(zip(universe, yf_tickers))
    yf_to_ric_map = {v: k for k, v in ric_to_yf_map.items()}

    # ── Price data ────────────────────────────────────────────────────────────
    print("[Strategy] Fetching price data ...")
    all_tickers = yf_tickers + [MARKET_TICKER, VIX_TICKER]
    prices = _fetch_price_data(all_tickers, lookback_days)

    market_prices = prices[MARKET_TICKER].dropna()
    vix_prices    = prices[VIX_TICKER].dropna()
    stock_prices  = prices.drop(columns=[MARKET_TICKER, VIX_TICKER], errors="ignore")

    # Drop tickers with insufficient history
    min_bars = max(beta_window, vol_window) + 10
    stock_prices = stock_prices.dropna(axis=1, thresh=min_bars)
    valid_yf = stock_prices.columns.tolist()
    print(f"[Strategy] {len(valid_yf)} tickers with sufficient data")

    # ── Returns ───────────────────────────────────────────────────────────────
    stock_returns  = stock_prices.pct_change().dropna(how="all")
    market_returns = market_prices.pct_change().dropna()
    common_idx     = stock_returns.index.intersection(market_returns.index)
    stock_returns  = stock_returns.loc[common_idx]
    market_returns = market_returns.loc[common_idx]

    # ── Beta (QRT formula) ────────────────────────────────────────────────────
    betas = _compute_betas(stock_returns, market_returns, beta_window)

    # ── Excess returns  r_A - beta_A * r_M ───────────────────────────────────
    excess_returns = _compute_excess_returns(stock_returns, market_returns, betas)

    # ── VIX (latest close) ────────────────────────────────────────────────────
    vix_current = float(vix_prices.iloc[-1])
    print(f"[Strategy] VIX = {vix_current:.2f}")

    # ── Signals ───────────────────────────────────────────────────────────────
    vol_score  = _compute_volatility_score(excess_returns, vix_current, vol_window)
    tech_score = _compute_technical_score(excess_returns)

    # ── Split universe by volatility ─────────────────────────────────────────
    vol_ranked      = vol_score.dropna().sort_values(ascending=False)
    top_vol_tickers = vol_ranked.head(top_vol_count).index.tolist()
    bot_vol_tickers = vol_ranked.tail(bot_vol_count).index.tolist()

    # ── Fundamental score (with disk cache) ───────────────────────────────────
    all_filtered = list(set(top_vol_tickers + bot_vol_tickers))
    print(f"[Strategy] Fetching fundamentals for {len(all_filtered)} stocks ...")
    fund_score = _compute_fundamental_score(all_filtered)

    # ── Portfolio construction ────────────────────────────────────────────────
    top_budget = total_notional * top_vol_frac
    bot_budget = total_notional * (1.0 - top_vol_frac)

    long_notionals  = {}   # yf_ticker → positive notional
    short_notionals = {}   # yf_ticker → positive notional (sign added later)

    # TOP-VOL bucket: long-short
    if top_vol_tickers:
        fs = fund_score.reindex(top_vol_tickers).fillna(0.0)
        ts = tech_score.reindex(top_vol_tickers).fillna(0.0)

        f_high_thresh = fs.quantile(1 - fund_pct)   # top 30% F_A
        f_low_thresh  = fs.quantile(fund_pct)        # bottom 30% F_A
        t_low_thresh  = ts.quantile(tech_pct)        # bottom 30% T_A
        t_high_thresh = ts.quantile(1 - tech_pct)   # top 30% T_A

        # LONG: good fundamentals AND dip (T_A < 0)
        long_mask  = (fs >= f_high_thresh) & (ts <= t_low_thresh) & (ts < 0)
        # SHORT: bad fundamentals AND at a peak (T_A > 0)
        short_mask = (fs <= f_low_thresh)  & (ts >= t_high_thresh) & (ts > 0)

        long_tickers  = fs[long_mask].index.tolist()
        short_tickers = fs[short_mask].index.tolist()

        total_legs = len(long_tickers) + len(short_tickers)
        if total_legs > 0:
            per_stock = top_budget / total_legs
            for t in long_tickers:
                long_notionals[t] = per_stock
            for t in short_tickers:
                short_notionals[t] = per_stock

        print(f"[Strategy] Top-vol bucket  → {len(long_tickers)} longs, {len(short_tickers)} shorts")

    # BOTTOM-VOL bucket: long-only quality stocks
    if bot_vol_tickers:
        fs = fund_score.reindex(bot_vol_tickers).fillna(0.0)
        f_high_thresh = fs.quantile(1 - fund_pct)
        stable = fs[fs >= f_high_thresh].index.tolist()

        if stable:
            per_stock = bot_budget / len(stable)
            for t in stable:
                long_notionals[t] = long_notionals.get(t, 0.0) + per_stock

        print(f"[Strategy] Bottom-vol bucket → {len(stable)} longs")

    # ── Build targets DataFrame ───────────────────────────────────────────────
    records = []
    for yf_t, notional in long_notionals.items():
        ric = yf_to_ric_map.get(yf_t, yf_t)
        records.append({"internal_code": ric, "currency": "USD", "target_notional":  notional})
    for yf_t, notional in short_notionals.items():
        ric = yf_to_ric_map.get(yf_t, yf_t)
        records.append({"internal_code": ric, "currency": "USD", "target_notional": -notional})

    if not records:
        print("[Strategy] Warning: no positions generated")
        return pd.DataFrame(columns=["internal_code", "currency", "target_notional"])

    targets = (
        pd.DataFrame(records)
        .groupby(["internal_code", "currency"], as_index=False)["target_notional"]
        .sum()
    )
    targets = targets[targets["target_notional"] != 0].reset_index(drop=True)

    gmv = targets["target_notional"].abs().sum()
    n_long  = (targets["target_notional"] > 0).sum()
    n_short = (targets["target_notional"] < 0).sum()
    print(f"[Strategy] Final portfolio: {n_long} longs, {n_short} shorts, GMV = ${gmv:,.0f}")

    return targets


# ── Data helpers ──────────────────────────────────────────────────────────────

def _ric_to_yf(ric: str) -> str:
    """Convert a Reuters RIC to a yfinance ticker symbol."""
    special = {"BRKb.N": "BRK-B", "BRKa.N": "BRK-A", "BRKB.N": "BRK-B", "BRKA.N": "BRK-A"}
    if ric in special:
        return special[ric]
    for suffix in (".OQ", ".N", ".A", ".P", ".OA", ".PK"):
        if ric.endswith(suffix):
            return ric[: -len(suffix)]
    return ric


_PRICES_CACHE_FILE   = data_path / "prices_cache.parquet"
_PRICES_PARTIAL_FILE = data_path / "prices_partial.parquet"
_PRICES_PARTIAL_META = data_path / "prices_partial_meta.json"
_PRICES_CACHE_AGE_HOURS = 12   # re-download after half a day


def _patch_cache(cached: pd.DataFrame, missing: list, age_hours: float) -> pd.DataFrame:
    """Download only the tickers absent from the cache and merge them in."""
    import time
    start = cached.index[0].strftime("%Y-%m-%d")
    batch_size = 50
    chunks = [missing[i:i + batch_size] for i in range(0, len(missing), batch_size)]
    new_prices = []
    for i, chunk in enumerate(chunks):
        print(f"[Data] Patch batch {i + 1}/{len(chunks)} ({len(chunk)} tickers) ...")
        for attempt in range(4):
            try:
                raw = yf.download(chunk, start=start, auto_adjust=True, progress=False, threads=False)
                break
            except Exception as e:
                if attempt == 3:
                    print(f"[Data] Patch batch {i + 1} failed: {e}")
                    raw = pd.DataFrame()
                else:
                    wait = 15 * (2 ** attempt)
                    print(f"[Data] Retrying in {wait}s ...")
                    time.sleep(wait)
        if not raw.empty:
            prices = raw["Close"] if isinstance(raw.columns, pd.MultiIndex) else raw[["Close"]]
            if not isinstance(raw.columns, pd.MultiIndex):
                prices.columns = chunk[:1]
            new_prices.append(prices)
        time.sleep(3)
    if new_prices:
        merged = pd.concat([cached] + new_prices, axis=1)
        merged.to_parquet(_PRICES_CACHE_FILE)
        print(f"[Data] Cache patched: now {merged.shape[1]} tickers")
        return merged
    return cached


def _fetch_price_data(yf_tickers: list, lookback_days: int, batch_size: int = 50) -> pd.DataFrame:
    """
    Download adjusted close prices with resumable progress.

    - If a complete cache from the last 12 hours exists, returns it immediately.
    - Otherwise, checks for a partial download from today and only fetches
      the remaining tickers, picking up where a previous interrupted run left off.
    - Saves progress after every batch so failures never lose work already done.
    """
    import time

    today = datetime.now().date().isoformat()

    # ── Full cache hit ────────────────────────────────────────────────────────
    if _PRICES_CACHE_FILE.exists():
        try:
            mtime = datetime.fromtimestamp(_PRICES_CACHE_FILE.stat().st_mtime)
            age_hours = (datetime.now() - mtime).total_seconds() / 3600
            if age_hours <= _PRICES_CACHE_AGE_HOURS:
                cached = pd.read_parquet(_PRICES_CACHE_FILE)
                missing = [t for t in yf_tickers if t not in cached.columns]
                if not missing:
                    print(f"[Data] Using cached price data ({age_hours:.1f}h old)")
                    return cached
                print(f"[Data] Cache is {age_hours:.1f}h old but missing {len(missing)} tickers — downloading them now ...")
                return _patch_cache(cached, missing, age_hours)
        except Exception:
            pass

    # ── Load partial progress from today ─────────────────────────────────────
    partial_df = pd.DataFrame()
    downloaded = set()

    if _PRICES_PARTIAL_META.exists() and _PRICES_PARTIAL_FILE.exists():
        try:
            meta = json.loads(_PRICES_PARTIAL_META.read_text())
            if meta.get("date") == today:
                partial_df = pd.read_parquet(_PRICES_PARTIAL_FILE)
                downloaded = set(meta.get("downloaded", []))
                print(f"[Data] Resuming: {len(downloaded)} tickers already downloaded")
        except Exception:
            pass

    # ── Determine which tickers still need downloading ────────────────────────
    remaining = [t for t in yf_tickers if t not in downloaded]
    start = (datetime.now() - timedelta(days=lookback_days)).strftime("%Y-%m-%d")
    chunks = [remaining[i:i + batch_size] for i in range(0, len(remaining), batch_size)]

    print(f"[Data] {len(remaining)} tickers to download in {len(chunks)} batches")

    for i, chunk in enumerate(chunks):
        print(f"[Data] Batch {i + 1}/{len(chunks)} ({len(chunk)} tickers) ...")

        raw = pd.DataFrame()
        for attempt in range(4):
            try:
                raw = yf.download(chunk, start=start, auto_adjust=True, progress=False, threads=False)
                break
            except Exception as e:
                if attempt == 3:
                    print(f"[Data] Batch {i + 1} permanently failed: {e}")
                else:
                    wait = 15 * (2 ** attempt)   # 15s, 30s, 60s
                    print(f"[Data] Error: {e}. Retrying in {wait}s ...")
                    time.sleep(wait)

        if not raw.empty:
            prices = raw["Close"] if isinstance(raw.columns, pd.MultiIndex) else raw[["Close"]]
            if not isinstance(raw.columns, pd.MultiIndex):
                prices.columns = chunk[:1]
            partial_df = pd.concat([partial_df, prices], axis=1) if not partial_df.empty else prices

        # Only mark as downloaded if we actually got data back
        if not raw.empty:
            downloaded.update(chunk)
        else:
            print(f"[Data] Batch {i + 1} returned no data — will retry on next run")
        if not partial_df.empty:
            partial_df.to_parquet(_PRICES_PARTIAL_FILE)
        _PRICES_PARTIAL_META.write_text(json.dumps({"date": today, "downloaded": list(downloaded)}))

        time.sleep(3)   # pause between batches

    if partial_df.empty:
        return pd.DataFrame()

    # ── Promote partial → full cache and clean up ─────────────────────────────
    partial_df.to_parquet(_PRICES_CACHE_FILE)
    _PRICES_PARTIAL_FILE.unlink(missing_ok=True)
    _PRICES_PARTIAL_META.unlink(missing_ok=True)
    print(f"[Data] Download complete. Cached to {_PRICES_CACHE_FILE}")
    return partial_df


# ── Signal computation ────────────────────────────────────────────────────────

def _compute_betas(
    stock_returns: pd.DataFrame,
    market_returns: pd.Series,
    window: int,
) -> pd.Series:
    """
    QRT shrinkage beta: Beta = 0.2 + 0.8 * cov_Nd(stock, market) / var_Nd(market)
    """
    r_s = stock_returns.iloc[-window:]
    r_m = market_returns.iloc[-window:]
    market_var = r_m.var()
    if market_var == 0:
        return pd.Series(1.0, index=stock_returns.columns)
    cov_with_market = r_s.apply(lambda col: col.cov(r_m))
    return 0.2 + 0.8 * (cov_with_market / market_var)


def _compute_excess_returns(
    stock_returns: pd.DataFrame,
    market_returns: pd.Series,
    betas: pd.Series,
) -> pd.DataFrame:
    """r_excess[t, A] = r[t, A] - beta[A] * r_market[t]"""
    beta_vec = betas.reindex(stock_returns.columns).fillna(1.0)
    hedge = pd.DataFrame(
        np.outer(market_returns, beta_vec),
        index=market_returns.index,
        columns=stock_returns.columns,
    )
    common = stock_returns.index.intersection(hedge.index)
    return stock_returns.loc[common] - hedge.loc[common]


def _compute_volatility_score(
    excess_returns: pd.DataFrame,
    vix_current: float,
    window: int,
) -> pd.Series:
    """V_A = annualised_sigma_A / (VIX / 100)"""
    vol = excess_returns.iloc[-window:].std() * np.sqrt(252)
    return vol / (vix_current / 100.0)


def _compute_technical_score(
    excess_returns: pd.DataFrame,
    window_short: int = 5,
    window_long: int = 10,
) -> pd.Series:
    """
    T_A measures where the current cumulative excess return sits within its
    recent high/low range, averaged over a 5-day and 10-day window.
      T_A > 0  →  near a high (candidate for shorting under mean-reversion)
      T_A < 0  →  near a low  (candidate for going long under mean-reversion)
    """
    cum = excess_returns.cumsum()
    last   = cum.iloc[-1]
    high_5 = cum.iloc[-window_short:].max()
    low_5  = cum.iloc[-window_short:].min()
    high_10= cum.iloc[-window_long:].max()
    low_10 = cum.iloc[-window_long:].min()

    range_5  = (high_5  - low_5).replace(0, np.nan)
    range_10 = (high_10 - low_10).replace(0, np.nan)

    # Fractional position within range: 0 = at low, 1 = at high
    pos_5  = (last - low_5)  / range_5
    pos_10 = (last - low_10) / range_10

    # Centre around 0: positive = near high, negative = near low
    return ((pos_5 + pos_10) / 2 - 0.5).fillna(0.0)


# ── Fundamental score (with disk cache) ───────────────────────────────────────

def _compute_fundamental_score(yf_tickers: list) -> pd.Series:
    """
    F_A from trailing P/E (lower = better), D/E ratio (lower = better),
    and FCF yield (higher = better). Results cached to disk for 7 days.
    """
    cache = _load_cache()
    now   = datetime.now()

    stale = [
        t for t in yf_tickers
        if t not in cache
        or (now - datetime.fromisoformat(cache[t]["date"])).days > CACHE_MAX_AGE_DAYS
    ]

    if stale:
        print(f"[Strategy] Downloading fundamental data for {len(stale)} tickers ...")
        for ticker in stale:
            try:
                info = yf.Ticker(ticker).info
                cache[ticker] = {
                    "date":       now.isoformat(),
                    "pe":         info.get("trailingPE"),
                    "de":         info.get("debtToEquity"),
                    "fcf":        info.get("freeCashflow"),
                    "market_cap": info.get("marketCap"),
                }
            except Exception:
                cache[ticker] = {"date": now.isoformat()}
        _save_cache(cache)

    scores = {t: _score_one(cache.get(t, {})) for t in yf_tickers}
    return pd.Series(scores)


def _score_one(data: dict) -> float:
    """Score a single stock's fundamentals; higher = healthier."""
    def to_float(v):
        try:
            return float(v)
        except (TypeError, ValueError):
            return None

    components = []

    pe = to_float(data.get("pe"))
    if pe is not None and pe > 0:
        components.append(-pe)                          # lower P/E → better value

    de = to_float(data.get("de"))
    if de is not None and de >= 0:
        components.append(-de)                          # lower D/E → less leverage

    fcf    = to_float(data.get("fcf"))
    mktcap = to_float(data.get("market_cap"))
    if fcf is not None and mktcap and mktcap > 0:
        components.append(fcf / mktcap * 100)           # FCF yield (%) → higher = better

    return float(np.mean(components)) if components else 0.0


def _load_cache() -> dict:
    if FUNDAMENTALS_CACHE_FILE.exists():
        try:
            with FUNDAMENTALS_CACHE_FILE.open("r") as f:
                return json.load(f)
        except Exception:
            return {}
    return {}


def _save_cache(cache: dict) -> None:
    FUNDAMENTALS_CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
    with FUNDAMENTALS_CACHE_FILE.open("w") as f:
        json.dump(cache, f)
