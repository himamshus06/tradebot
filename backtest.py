#!/usr/bin/env python3
# ─────────────────────────────────────────────
#  backtest.py  –  Offline backtester
#  Uses Angel One for historical data (free)
#
#  Usage:
#    python backtest.py                      # default symbol + 60 days
#    python backtest.py --symbol INFY --days 90
#    python backtest.py --strategy ORB
#    python backtest.py --csv mydata.csv
# ─────────────────────────────────────────────

import argparse
import logging
import sys
import pandas as pd
import config
from strategy.indicators import ema, rsi as compute_rsi
from strategy.signals    import get_signal, Signal, compute_position_size

logging.basicConfig(level=logging.WARNING)


def load_from_angel(symbol: str, days: int) -> list[dict]:
    from login import login
    broker = login()
    return broker.get_historical(symbol, days=days)


def load_from_csv(path: str) -> list[dict]:
    df = pd.read_csv(path, parse_dates=["date"])
    return df.to_dict("records")


class BacktestResult:
    def __init__(self):
        self.trades: list[dict] = []
        self.equity_curve: list[float] = []

    def add_trade(self, t: dict):
        self.trades.append(t)

    def summary(self) -> dict:
        if not self.trades:
            return {"error": "No trades executed"}
        pnls   = [t["pnl"] for t in self.trades]
        wins   = [p for p in pnls if p > 0]
        losses = [p for p in pnls if p < 0]
        total  = sum(pnls)
        avg_w  = sum(wins)   / len(wins)   if wins   else 0
        avg_l  = sum(losses) / len(losses) if losses else 0
        return {
            "total_trades"  : len(pnls),
            "wins"          : len(wins),
            "losses"        : len(losses),
            "win_rate"      : len(wins) / len(pnls) * 100,
            "total_pnl"     : total,
            "avg_win"       : avg_w,
            "avg_loss"      : avg_l,
            "profit_factor" : abs(sum(wins)/sum(losses)) if losses else float("inf"),
            "expectancy"    : (len(wins)/len(pnls)*avg_w + len(losses)/len(pnls)*avg_l),
            "max_drawdown"  : self._max_dd(),
            "return_pct"    : total / config.INITIAL_CAPITAL * 100,
        }

    def _max_dd(self) -> float:
        if not self.equity_curve:
            return 0.0
        peak, max_dd = self.equity_curve[0], 0.0
        for v in self.equity_curve:
            peak = max(peak, v)
            max_dd = max(max_dd, (peak - v) / peak * 100)
        return max_dd


def run_backtest(candles: list[dict],
                 symbol: str = "BACKTEST") -> BacktestResult:
    result   = BacktestResult()
    equity   = config.INITIAL_CAPITAL
    position = None

    warmup = max(config.SLOW_MA, config.RSI_PERIOD) + 5

    for i in range(warmup, len(candles)):
        window = candles[:i+1]
        price  = candles[i]["close"]

        # Exit checks
        if position:
            hard_stop = position["entry"] * (1 - config.STOP_LOSS_PCT)
            peak      = position.get("peak", position["entry"])
            if price > peak:
                position["peak"] = price
                peak = price

            exit_reason = None
            if price <= hard_stop:
                exit_reason = "StopLoss"
            elif config.TRAILING_STOP and price <= peak * (1 - config.TRAILING_PCT):
                exit_reason = "TrailingStop"
            elif config.TARGET_PCT > 0 and price >= position["entry"] * (1 + config.TARGET_PCT):
                exit_reason = "ProfitTarget"

            if exit_reason:
                pnl     = (price - position["entry"]) * position["qty"]
                equity += pnl
                result.add_trade({
                    "symbol"     : symbol,
                    "entry_date" : position["date"],
                    "exit_date"  : candles[i]["date"],
                    "entry_price": position["entry"],
                    "exit_price" : price,
                    "qty"        : position["qty"],
                    "pnl"        : pnl,
                    "exit_reason": exit_reason,
                })
                result.equity_curve.append(equity)
                position = None
                continue

        sig = get_signal(window, symbol)

        if sig.signal == Signal.BUY and position is None:
            qty = compute_position_size(equity, price, confidence=sig.confidence)
            position = {"entry": price, "qty": qty,
                        "date": candles[i]["date"], "peak": price}

        elif sig.signal == Signal.SELL and position:
            pnl     = (price - position["entry"]) * position["qty"]
            equity += pnl
            result.add_trade({
                "symbol"     : symbol,
                "entry_date" : position["date"],
                "exit_date"  : candles[i]["date"],
                "entry_price": position["entry"],
                "exit_price" : price,
                "qty"        : position["qty"],
                "pnl"        : pnl,
                "exit_reason": "Signal",
            })
            result.equity_curve.append(equity)
            position = None

    return result


def print_results(symbol: str, result: BacktestResult):
    s = result.summary()
    if "error" in s:
        print(f"\n⚠️  {s['error']}")
        return
    print(f"\n{'═'*55}")
    print(f"  BACKTEST — {symbol}  [{config.ACTIVE_STRATEGY}]")
    print(f"{'═'*55}")
    print(f"  Total Trades    : {s['total_trades']}")
    print(f"  Win / Loss      : {s['wins']} / {s['losses']}")
    print(f"  Win Rate        : {s['win_rate']:.1f}%")
    print(f"  Total P&L       : ₹{s['total_pnl']:+,.2f}")
    print(f"  Return          : {s['return_pct']:+.2f}%")
    print(f"  Avg Win         : ₹{s['avg_win']:+,.2f}")
    print(f"  Avg Loss        : ₹{s['avg_loss']:+,.2f}")
    print(f"  Profit Factor   : {s['profit_factor']:.2f}")
    print(f"  Expectancy      : ₹{s['expectancy']:+,.2f}/trade")
    print(f"  Max Drawdown    : {s['max_drawdown']:.2f}%")
    print(f"{'═'*55}\n")
    if result.trades:
        print(f"  {'Entry':<22}{'Exit':<22}{'Entry₹':>8}{'Exit₹':>8}{'P&L':>10}  Reason")
        print(f"  {'─'*82}")
        for t in result.trades:
            ed  = str(t["entry_date"])[:16]
            xd  = str(t["exit_date"])[:16]
            pnl = f"{t['pnl']:+,.0f}"
            print(f"  {ed:<22}{xd:<22}"
                  f"{t['entry_price']:>8.2f}{t['exit_price']:>8.2f}"
                  f"{pnl:>10}  {t['exit_reason']}")
    print()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Backtester — Angel One data")
    parser.add_argument("--symbol",   default=config.WATCHLIST[0])
    parser.add_argument("--days",     type=int, default=60)
    parser.add_argument("--strategy", default=None,
                        help="Override ACTIVE_STRATEGY for this run")
    parser.add_argument("--csv",      default=None)
    args = parser.parse_args()

    if args.strategy:
        config.ACTIVE_STRATEGY = args.strategy.upper()

    print(f"\nBacktesting {args.symbol} | Strategy: {config.ACTIVE_STRATEGY} | "
          f"{'CSV' if args.csv else f'{args.days} days via Angel One'}")

    candles = load_from_csv(args.csv) if args.csv else load_from_angel(args.symbol, args.days)
    result  = run_backtest(candles, args.symbol)
    print_results(args.symbol, result)
