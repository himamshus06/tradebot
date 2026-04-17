# ─────────────────────────────────────────────
#  engine/portfolio.py
#  Tracks virtual P&L, open positions, trade log
# ─────────────────────────────────────────────

from dataclasses import dataclass, field
from datetime import datetime
import logging
import config

logger = logging.getLogger(__name__)


@dataclass
class Position:
    symbol    : str
    qty       : int
    entry_price: float
    entry_time : datetime = field(default_factory=datetime.now)
    side      : str = "LONG"   # LONG | SHORT (intraday, MIS)

    @property
    def investment(self) -> float:
        return self.qty * self.entry_price

    def unrealised_pnl(self, ltp: float) -> float:
        if self.side == "LONG":
            return (ltp - self.entry_price) * self.qty
        return (self.entry_price - ltp) * self.qty

    def __repr__(self):
        return (f"Position({self.symbol} | {self.side} "
                f"{self.qty}qty @ ₹{self.entry_price:.2f})")


@dataclass
class Trade:
    symbol     : str
    side       : str        # BUY / SELL
    qty        : int
    entry_price: float
    exit_price : float
    entry_time : datetime
    exit_time  : datetime = field(default_factory=datetime.now)

    @property
    def pnl(self) -> float:
        if self.side == "BUY":
            return (self.exit_price - self.entry_price) * self.qty
        return (self.entry_price - self.exit_price) * self.qty

    @property
    def pnl_pct(self) -> float:
        return self.pnl / (self.entry_price * self.qty) * 100


class Portfolio:
    def __init__(self, capital: float = config.INITIAL_CAPITAL):
        self.initial_capital  = capital
        self.available_capital = capital
        self.positions: dict[str, Position] = {}   # symbol → Position
        self.trade_log: list[Trade] = []

    # ── Open a position ───────────────────────

    def open_position(self, symbol: str, qty: int,
                      price: float, side: str = "LONG"):
        if symbol in self.positions:
            logger.warning(f"Already in position for {symbol}, skipping.")
            return

        cost = qty * price
        if cost > self.available_capital:
            logger.warning(f"Insufficient capital for {symbol}: "
                           f"need ₹{cost:.0f}, have ₹{self.available_capital:.0f}")
            return

        self.available_capital -= cost
        self.positions[symbol] = Position(symbol, qty, price, side=side)
        logger.info(f"OPENED  {side} {qty}x{symbol} @ ₹{price:.2f} "
                    f"| Capital left: ₹{self.available_capital:,.0f}")

    # ── Close a position ──────────────────────

    def close_position(self, symbol: str, price: float) -> float | None:
        if symbol not in self.positions:
            logger.warning(f"No open position for {symbol}")
            return None

        pos = self.positions.pop(symbol)
        proceeds = pos.qty * price
        self.available_capital += proceeds

        trade = Trade(
            symbol      = symbol,
            side        = "BUY" if pos.side == "LONG" else "SELL",
            qty         = pos.qty,
            entry_price = pos.entry_price,
            exit_price  = price,
            entry_time  = pos.entry_time,
        )
        self.trade_log.append(trade)

        pnl_str = f"+₹{trade.pnl:.2f}" if trade.pnl >= 0 else f"-₹{abs(trade.pnl):.2f}"
        logger.info(f"CLOSED  {symbol} @ ₹{price:.2f} | PnL: {pnl_str} "
                    f"({trade.pnl_pct:+.2f}%)")
        return trade.pnl

    # ── Summary ───────────────────────────────

    def total_pnl(self) -> float:
        return sum(t.pnl for t in self.trade_log)

    def unrealised_pnl(self, ltp_map: dict[str, float]) -> float:
        return sum(
            pos.unrealised_pnl(ltp_map.get(sym, pos.entry_price))
            for sym, pos in self.positions.items()
        )

    def equity(self, ltp_map: dict[str, float] | None = None) -> float:
        base = self.available_capital + sum(
            p.investment for p in self.positions.values()
        )
        return base + (self.unrealised_pnl(ltp_map) if ltp_map else 0)

    def summary(self) -> dict:
        return {
            "initial_capital"  : self.initial_capital,
            "available_capital": self.available_capital,
            "open_positions"   : len(self.positions),
            "total_trades"     : len(self.trade_log),
            "realised_pnl"     : self.total_pnl(),
            "win_rate"         : self._win_rate(),
        }

    def _win_rate(self) -> float:
        if not self.trade_log:
            return 0.0
        wins = sum(1 for t in self.trade_log if t.pnl > 0)
        return wins / len(self.trade_log) * 100

    def print_summary(self):
        s = self.summary()
        print("\n" + "─" * 45)
        print("  PAPER TRADING SUMMARY")
        print("─" * 45)
        print(f"  Initial Capital  : ₹{s['initial_capital']:>12,.0f}")
        print(f"  Available Cash   : ₹{s['available_capital']:>12,.0f}")
        print(f"  Realised P&L     : ₹{s['realised_pnl']:>+12,.2f}")
        print(f"  Open Positions   : {s['open_positions']}")
        print(f"  Total Trades     : {s['total_trades']}")
        print(f"  Win Rate         : {s['win_rate']:.1f}%")
        print("─" * 45 + "\n")

    def print_trade_log(self):
        if not self.trade_log:
            print("No completed trades yet.")
            return
        print(f"\n{'Symbol':<12}{'Side':<6}{'Qty':<6}"
              f"{'Entry':>10}{'Exit':>10}{'P&L':>10}{'%':>8}")
        print("─" * 62)
        for t in self.trade_log:
            pnl_s = f"{t.pnl:+,.2f}"
            pct_s = f"{t.pnl_pct:+.2f}%"
            print(f"{t.symbol:<12}{t.side:<6}{t.qty:<6}"
                  f"{t.entry_price:>10.2f}{t.exit_price:>10.2f}"
                  f"{pnl_s:>10}{pct_s:>8}")
        print()
