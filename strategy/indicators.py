# ─────────────────────────────────────────────
#  strategy/indicators.py
#  All technical indicator computations
# ─────────────────────────────────────────────

import pandas as pd
import numpy as np


def ema(series: pd.Series, period: int) -> pd.Series:
    return series.ewm(span=period, adjust=False).mean()


def rsi(series: pd.Series, period: int = 14) -> pd.Series:
    delta    = series.diff()
    gain     = delta.clip(lower=0)
    loss     = -delta.clip(upper=0)
    avg_gain = gain.ewm(com=period - 1, adjust=False).mean()
    avg_loss = loss.ewm(com=period - 1, adjust=False).mean()
    rs       = avg_gain / avg_loss.replace(0, 1e-10)
    return 100 - (100 / (1 + rs))


def vwap(df: pd.DataFrame) -> pd.Series:
    """
    Intraday VWAP — cumulative (price * volume) / cumulative volume.
    df must have: high, low, close, volume
    """
    typical = (df["high"] + df["low"] + df["close"]) / 3
    cum_pv  = (typical * df["volume"]).cumsum()
    cum_vol = df["volume"].cumsum().replace(0, 1e-10)
    return cum_pv / cum_vol


def atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    """Average True Range — measures volatility."""
    high, low, close = df["high"], df["low"], df["close"]
    tr = pd.concat([
        high - low,
        (high - close.shift()).abs(),
        (low  - close.shift()).abs(),
    ], axis=1).max(axis=1)
    return tr.ewm(span=period, adjust=False).mean()


def bollinger_bands(series: pd.Series, period: int = 20,
                    std_dev: float = 2.0):
    """Returns (upper, mid, lower)."""
    mid   = series.rolling(period).mean()
    sigma = series.rolling(period).std()
    return mid + std_dev * sigma, mid, mid - std_dev * sigma


def volume_ma(series: pd.Series, period: int = 20) -> pd.Series:
    return series.rolling(period).mean()


def macd(series: pd.Series,
         fast: int = 12, slow: int = 26,
         signal: int = 9):
    """Returns (macd_line, signal_line, histogram)."""
    fast_ema   = ema(series, fast)
    slow_ema   = ema(series, slow)
    macd_line  = fast_ema - slow_ema
    signal_line = macd_line.ewm(span=signal, adjust=False).mean()
    histogram  = macd_line - signal_line
    return macd_line, signal_line, histogram
