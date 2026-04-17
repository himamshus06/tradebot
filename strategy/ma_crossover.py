# ─────────────────────────────────────────────
#  strategy/ma_crossover.py
#  EMA(fast) × EMA(slow) crossover + RSI filter
# ─────────────────────────────────────────────

import pandas as pd
import logging
import config

logger = logging.getLogger(__name__)


class Signal:
    BUY  = "BUY"
    SELL = "SELL"
    HOLD = "HOLD"


def compute_ema(series: pd.Series, period: int) -> pd.Series:
    return series.ewm(span=period, adjust=False).mean()


def compute_rsi(series: pd.Series, period: int = 14) -> pd.Series:
    delta  = series.diff()
    gain   = delta.clip(lower=0)
    loss   = -delta.clip(upper=0)
    avg_gain = gain.ewm(com=period - 1, adjust=False).mean()
    avg_loss = loss.ewm(com=period - 1, adjust=False).mean()
    rs  = avg_gain / avg_loss.replace(0, 1e-10)
    rsi = 100 - (100 / (1 + rs))
    return rsi


def generate_signal(candles: list[dict],
                    fast: int = config.FAST_MA,
                    slow: int = config.SLOW_MA) -> str:
    """
    Returns Signal.BUY / Signal.SELL / Signal.HOLD.

    BUY  → fast EMA crosses ABOVE slow EMA  (+ RSI filter if enabled)
    SELL → fast EMA crosses BELOW slow EMA
    HOLD → no crossover, or RSI filter blocks entry
    """
    min_candles = max(slow, config.RSI_PERIOD) + 2
    if len(candles) < min_candles:
        logger.debug("Not enough candles to compute signal.")
        return Signal.HOLD

    df = pd.DataFrame(candles)
    df["ema_fast"] = compute_ema(df["close"], fast)
    df["ema_slow"] = compute_ema(df["close"], slow)
    df["rsi"]      = compute_rsi(df["close"], config.RSI_PERIOD)

    prev = df.iloc[-2]
    curr = df.iloc[-1]

    prev_above = prev["ema_fast"] > prev["ema_slow"]
    curr_above = curr["ema_fast"] > curr["ema_slow"]

    if not prev_above and curr_above:
        # RSI filter: skip if overbought
        if config.RSI_FILTER and curr["rsi"] >= config.RSI_OVERBOUGHT:
            logger.info(f"BUY signal blocked by RSI filter: "
                        f"RSI={curr['rsi']:.1f} ≥ {config.RSI_OVERBOUGHT}")
            return Signal.HOLD
        logger.info(f"BUY signal: EMA{fast} crossed above EMA{slow} "
                    f"@ close={curr['close']:.2f}  RSI={curr['rsi']:.1f}")
        return Signal.BUY

    if prev_above and not curr_above:
        logger.info(f"SELL signal: EMA{fast} crossed below EMA{slow} "
                    f"@ close={curr['close']:.2f}  RSI={curr['rsi']:.1f}")
        return Signal.SELL

    return Signal.HOLD


def compute_position_size(capital: float, price: float,
                           risk_pct: float = config.RISK_PER_TRADE) -> int:
    risk_amount = capital * risk_pct
    qty = int(risk_amount / price)
    return max(qty, 1)

