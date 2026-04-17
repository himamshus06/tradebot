# ─────────────────────────────────────────────
#  strategy/signals.py
#  All strategy signal generators.
#  Each returns Signal.BUY / SELL / HOLD
#  plus a reason string and confidence (0-1).
# ─────────────────────────────────────────────

import pandas as pd
import logging
from dataclasses import dataclass
from datetime import datetime, time as dtime
import config
from strategy.indicators import ema, rsi, vwap, atr, volume_ma, macd

logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────
class Signal:
    BUY  = "BUY"
    SELL = "SELL"
    HOLD = "HOLD"


@dataclass
class SignalResult:
    signal    : str          # BUY | SELL | HOLD
    strategy  : str
    reason    : str
    confidence: float = 1.0  # 0–1
    rsi_val   : float = 0.0
    vwap_val  : float = 0.0


def _candles_to_df(candles: list[dict]) -> pd.DataFrame:
    df = pd.DataFrame(candles)
    # Kite returns 'date' as datetime; normalise
    if "date" in df.columns:
        df["date"] = pd.to_datetime(df["date"])
    return df


def _volume_ok(df: pd.DataFrame) -> bool:
    if not config.VOLUME_FILTER or len(df) < config.VOLUME_MA_PERIOD:
        return True
    vol_avg = volume_ma(df["volume"], config.VOLUME_MA_PERIOD).iloc[-1]
    return df["volume"].iloc[-1] >= vol_avg * 0.8   # at least 80% of avg


# ─────────────────────────────────────────────
#  1. MA CROSSOVER  (EMA fast × EMA slow)
# ─────────────────────────────────────────────

def ma_crossover_signal(candles: list[dict]) -> SignalResult:
    """
    Classic trend-following strategy.
    BUY  when fast EMA crosses above slow EMA.
    SELL when fast EMA crosses below slow EMA.
    Extra RSI filter prevents buying into overbought conditions.
    """
    fast, slow = config.FAST_MA, config.SLOW_MA
    df = _candles_to_df(candles)

    if len(df) < slow + 2:
        return SignalResult(Signal.HOLD, "MA_CROSSOVER", "not enough candles")

    df["ema_fast"] = ema(df["close"], fast)
    df["ema_slow"] = ema(df["close"], slow)
    df["rsi_val"]  = rsi(df["close"], config.RSI_PERIOD)

    prev, curr = df.iloc[-2], df.iloc[-1]
    prev_above = prev["ema_fast"] > prev["ema_slow"]
    curr_above = curr["ema_fast"] > curr["ema_slow"]
    rsi_now    = curr["rsi_val"]

    if not prev_above and curr_above:
        if config.RSI_FILTER and rsi_now >= config.RSI_OVERBOUGHT:
            return SignalResult(Signal.HOLD, "MA_CROSSOVER",
                                f"RSI overbought ({rsi_now:.0f})", rsi_val=rsi_now)
        if not _volume_ok(df):
            return SignalResult(Signal.HOLD, "MA_CROSSOVER", "low volume", rsi_val=rsi_now)
        conf = min(1.0, (curr["ema_fast"] - curr["ema_slow"]) / curr["ema_slow"] * 50)
        return SignalResult(Signal.BUY, "MA_CROSSOVER",
                            f"EMA{fast} crossed above EMA{slow}, RSI={rsi_now:.0f}",
                            confidence=conf, rsi_val=rsi_now)

    if prev_above and not curr_above:
        return SignalResult(Signal.SELL, "MA_CROSSOVER",
                            f"EMA{fast} crossed below EMA{slow}, RSI={rsi_now:.0f}",
                            rsi_val=rsi_now)

    return SignalResult(Signal.HOLD, "MA_CROSSOVER",
                        f"no crossover, RSI={rsi_now:.0f}", rsi_val=rsi_now)


# ─────────────────────────────────────────────
#  2. OPENING RANGE BREAKOUT (ORB)
# ─────────────────────────────────────────────

_orb_ranges: dict[str, dict] = {}   # symbol → {high, low, date}


def orb_signal(candles: list[dict], symbol: str = "?") -> SignalResult:
    """
    Opening Range Breakout — captures the first N-minute range, then
    trades breakouts above (BUY) or below (SELL) that range.

    Best on high-momentum stocks at open (9:15–9:30).
    """
    df = _candles_to_df(candles)
    if df.empty or "date" not in df.columns:
        return SignalResult(Signal.HOLD, "ORB", "no date column")

    today = df["date"].iloc[-1].date()
    orb_end = dtime(*map(int, config.ORB_END_TIME.split(":")))

    # Build today's ORB range from first N minutes
    today_df = df[df["date"].dt.date == today]
    orb_df   = today_df[today_df["date"].dt.time <= orb_end]

    if orb_df.empty:
        return SignalResult(Signal.HOLD, "ORB", "no opening candles yet")

    orb_high = orb_df["high"].max()
    orb_low  = orb_df["low"].min()
    _orb_ranges[symbol] = {"high": orb_high, "low": orb_low, "date": today}

    # Only signal after ORB window closes
    curr_time = df["date"].iloc[-1].time()
    if curr_time <= orb_end:
        return SignalResult(Signal.HOLD, "ORB", "still in opening range window")

    curr  = df.iloc[-1]
    prev  = df.iloc[-2]
    price = curr["close"]

    if not _volume_ok(df):
        return SignalResult(Signal.HOLD, "ORB", "low volume")

    # Breakout above ORB high
    if prev["close"] <= orb_high < price:
        conf = min(1.0, (price - orb_high) / orb_high * 100)
        return SignalResult(Signal.BUY, "ORB",
                            f"breakout above ORB high ₹{orb_high:.2f}",
                            confidence=conf)

    # Breakdown below ORB low (exit signal)
    if price < orb_low:
        return SignalResult(Signal.SELL, "ORB",
                            f"breakdown below ORB low ₹{orb_low:.2f}")

    return SignalResult(Signal.HOLD, "ORB",
                        f"inside range [{orb_low:.2f}–{orb_high:.2f}]")


# ─────────────────────────────────────────────
#  3. RSI REVERSAL  (mean-reversion)
# ─────────────────────────────────────────────

def rsi_reversal_signal(candles: list[dict]) -> SignalResult:
    """
    Mean-reversion strategy — buys oversold dips, sells overbought peaks.
    Works best in range-bound / choppy markets, opposite to trend strategies.

    BUY  when RSI crosses up from oversold (< 35)
    SELL when RSI crosses down from overbought (> 65)
    """
    df = _candles_to_df(candles)
    if len(df) < config.RSI_PERIOD + 2:
        return SignalResult(Signal.HOLD, "RSI_REVERSAL", "not enough candles")

    df["rsi_val"] = rsi(df["close"], config.RSI_PERIOD)
    prev_rsi = df["rsi_val"].iloc[-2]
    curr_rsi = df["rsi_val"].iloc[-1]

    if not _volume_ok(df):
        return SignalResult(Signal.HOLD, "RSI_REVERSAL", "low volume", rsi_val=curr_rsi)

    # Oversold → rising: BUY
    if prev_rsi < config.RSI_OVERSOLD and curr_rsi >= config.RSI_OVERSOLD:
        conf = (config.RSI_OVERSOLD - prev_rsi) / config.RSI_OVERSOLD
        return SignalResult(Signal.BUY, "RSI_REVERSAL",
                            f"RSI crossed up from oversold ({curr_rsi:.0f})",
                            confidence=conf, rsi_val=curr_rsi)

    # Overbought → falling: SELL
    if prev_rsi > config.RSI_OVERBOUGHT and curr_rsi <= config.RSI_OVERBOUGHT:
        return SignalResult(Signal.SELL, "RSI_REVERSAL",
                            f"RSI crossed down from overbought ({curr_rsi:.0f})",
                            rsi_val=curr_rsi)

    return SignalResult(Signal.HOLD, "RSI_REVERSAL",
                        f"RSI={curr_rsi:.0f}", rsi_val=curr_rsi)


# ─────────────────────────────────────────────
#  4. VWAP  (institutional price anchor)
# ─────────────────────────────────────────────

def vwap_signal(candles: list[dict]) -> SignalResult:
    """
    VWAP is the most-watched intraday level by institutions.
    Price reclaiming VWAP from below = BUY (institutions stepping in).
    Price losing VWAP = SELL.
    Buffer prevents whipsaws around the line.
    """
    df = _candles_to_df(candles)
    if len(df) < 10:
        return SignalResult(Signal.HOLD, "VWAP", "not enough candles")

    df["vwap"] = vwap(df)
    prev  = df.iloc[-2]
    curr  = df.iloc[-1]
    vwap_now = curr["vwap"]
    buf  = vwap_now * config.VWAP_BUFFER_PCT

    if not _volume_ok(df):
        return SignalResult(Signal.HOLD, "VWAP", "low volume", vwap_val=vwap_now)

    # Cross above VWAP + buffer
    if prev["close"] < (vwap_now - buf) and curr["close"] > (vwap_now + buf):
        dist = (curr["close"] - vwap_now) / vwap_now
        conf = min(1.0, dist * 200)
        return SignalResult(Signal.BUY, "VWAP",
                            f"price crossed above VWAP ₹{vwap_now:.2f}",
                            confidence=conf, vwap_val=vwap_now)

    # Cross below VWAP - buffer
    if prev["close"] > (vwap_now + buf) and curr["close"] < (vwap_now - buf):
        return SignalResult(Signal.SELL, "VWAP",
                            f"price crossed below VWAP ₹{vwap_now:.2f}",
                            vwap_val=vwap_now)

    return SignalResult(Signal.HOLD, "VWAP",
                        f"price ₹{curr['close']:.2f} near VWAP ₹{vwap_now:.2f}",
                        vwap_val=vwap_now)


# ─────────────────────────────────────────────
#  5. CONFLUENCE  (multi-strategy vote)
# ─────────────────────────────────────────────

def confluence_signal(candles: list[dict],
                      symbol: str = "?") -> SignalResult:
    """
    Combines MA crossover + VWAP + RSI into one signal.
    Much higher quality entries — only trades when multiple
    strategies agree, dramatically reducing false signals.

    STRICT mode  : all 3 must agree
    MAJORITY mode: 2 out of 3 must agree (default)
    """
    ma   = ma_crossover_signal(candles)
    vw   = vwap_signal(candles)
    rv   = rsi_reversal_signal(candles)

    signals = [ma, vw, rv]
    buys  = sum(1 for s in signals if s.signal == Signal.BUY)
    sells = sum(1 for s in signals if s.signal == Signal.SELL)
    threshold = 3 if config.CONFLUENCE_STRICT else 2

    reasons = " | ".join(f"{s.strategy}:{s.signal}" for s in signals)

    if buys >= threshold:
        avg_conf = sum(s.confidence for s in signals if s.signal == Signal.BUY) / buys
        return SignalResult(Signal.BUY, "CONFLUENCE",
                            f"{buys}/3 agree BUY — {reasons}",
                            confidence=avg_conf,
                            rsi_val=rv.rsi_val,
                            vwap_val=vw.vwap_val)

    if sells >= threshold:
        return SignalResult(Signal.SELL, "CONFLUENCE",
                            f"{sells}/3 agree SELL — {reasons}",
                            rsi_val=rv.rsi_val,
                            vwap_val=vw.vwap_val)

    return SignalResult(Signal.HOLD, "CONFLUENCE",
                        f"no consensus — {reasons}",
                        rsi_val=rv.rsi_val,
                        vwap_val=vw.vwap_val)


# ─────────────────────────────────────────────
#  Router — pick strategy from config
# ─────────────────────────────────────────────

def get_signal(candles: list[dict], symbol: str = "?") -> SignalResult:
    """Main entry point. Routes to the active strategy."""
    s = config.ACTIVE_STRATEGY.upper()
    if s == "MA_CROSSOVER":
        return ma_crossover_signal(candles)
    elif s == "ORB":
        return orb_signal(candles, symbol)
    elif s == "RSI_REVERSAL":
        return rsi_reversal_signal(candles)
    elif s == "VWAP":
        return vwap_signal(candles)
    elif s == "CONFLUENCE":
        return confluence_signal(candles, symbol)
    else:
        logger.warning(f"Unknown strategy '{s}', defaulting to CONFLUENCE")
        return confluence_signal(candles, symbol)


def compute_position_size(capital: float, price: float,
                           risk_pct: float = config.RISK_PER_TRADE,
                           confidence: float = 1.0) -> int:
    """
    Size positions proportional to signal confidence.
    High-confidence signals get full risk allocation,
    weaker signals get scaled down.
    """
    scaled_risk = risk_pct * min(1.0, max(0.3, confidence))
    qty = int(capital * scaled_risk / price)
    return max(qty, 1)
