# ─────────────────────────────────────────────
#  engine/trader.py  – multi-strategy engine
#  Broker: Angel One SmartAPI
# ─────────────────────────────────────────────

import time
import logging
import threading
from datetime import datetime, time as dtime

import config
from broker.angel_broker     import AngelBroker
from strategy.signals         import get_signal, compute_position_size, Signal
from engine.portfolio         import Portfolio
from engine.telegram_alerts   import (
    alert_bot_started, alert_trade_open, alert_trade_close,
    alert_stop_loss, alert_squareoff
)

try:
    from dashboard.server import update_state, run_server as _run_server
    _DASHBOARD = True
except ImportError:
    _DASHBOARD = False
    def update_state(_): pass

logger = logging.getLogger(__name__)
_signals: list[dict] = []


def _log_signal(sig_type: str, text: str):
    _signals.append({"type": sig_type,
                      "time": datetime.now().strftime("%H:%M"),
                      "text": text})
    if len(_signals) > 50:
        _signals.pop(0)


def _now_time() -> dtime:
    return datetime.now().time()


def _is_market_open() -> bool:
    open_t  = dtime(*map(int, config.MARKET_OPEN.split(":")))
    close_t = dtime(*map(int, config.MARKET_CLOSE.split(":")))
    return open_t <= _now_time() <= close_t


def _is_squareoff_time() -> bool:
    return _now_time() >= dtime(*map(int, config.SQUARE_OFF.split(":")))


_INTERVAL_SECONDS = {
    "ONE_MINUTE"    : 60,
    "THREE_MINUTE"  : 180,
    "FIVE_MINUTE"   : 300,
    "TEN_MINUTE"    : 600,
    "FIFTEEN_MINUTE": 900,
    "THIRTY_MINUTE" : 1800,
    "ONE_HOUR"      : 3600,
}


class TradingEngine:
    def __init__(self, broker: AngelBroker):
        self.broker       = broker
        self.portfolio    = Portfolio()
        self._ltp_map     : dict[str, float] = {}
        self._peak_price  : dict[str, float] = {}
        self._equity_curve: list[dict]       = [
            {"t": datetime.now().strftime("%H:%M"), "v": config.INITIAL_CAPITAL}
        ]

    # ── Dashboard push ────────────────────────

    def _push_dashboard(self):
        positions_data = {
            sym: {
                "qty"        : pos.qty,
                "entry_price": pos.entry_price,
                "ltp"        : self._ltp_map.get(sym, pos.entry_price),
                "pnl"        : (self._ltp_map.get(sym, pos.entry_price)
                                - pos.entry_price) * pos.qty,
            }
            for sym, pos in self.portfolio.positions.items()
        }
        trades_data = [
            {"symbol": t.symbol, "side": t.side, "qty": t.qty,
             "entry_price": t.entry_price, "exit_price": t.exit_price,
             "pnl": t.pnl, "exit_reason": getattr(t, "exit_reason", "Signal")}
            for t in self.portfolio.trade_log
        ]
        update_state({
            "mode"          : "PAPER" if config.PAPER_TRADING else "LIVE",
            "capital_start" : self.portfolio.initial_capital,
            "capital_avail" : self.portfolio.available_capital,
            "realised_pnl"  : self.portfolio.total_pnl(),
            "unrealised_pnl": self.portfolio.unrealised_pnl(self._ltp_map),
            "positions"     : positions_data,
            "trades"        : trades_data,
            "equity_curve"  : self._equity_curve,
            "last_tick"     : datetime.now().strftime("%H:%M:%S"),
            "signals"       : list(_signals),
            "strategy"      : config.ACTIVE_STRATEGY,
        })

    # ── Exit logic ────────────────────────────

    def _check_exits(self, symbol: str, ltp: float) -> bool:
        if symbol not in self.portfolio.positions:
            return False
        pos       = self.portfolio.positions[symbol]
        hard_stop = pos.entry_price * (1 - config.STOP_LOSS_PCT)

        # 1. Hard stop-loss
        if ltp <= hard_stop:
            self._exit_position(symbol, ltp, "StopLoss")
            return True

        # 2. Trailing stop
        if config.TRAILING_STOP:
            peak = self._peak_price.get(symbol, pos.entry_price)
            if ltp > peak:
                self._peak_price[symbol] = ltp
                peak = ltp
            if ltp <= peak * (1 - config.TRAILING_PCT) and ltp > hard_stop:
                self._exit_position(symbol, ltp, "TrailingStop")
                return True

        # 3. Profit target
        if config.TARGET_PCT > 0:
            if ltp >= pos.entry_price * (1 + config.TARGET_PCT):
                self._exit_position(symbol, ltp, "ProfitTarget")
                return True

        return False

    def _exit_position(self, symbol: str, ltp: float, reason: str):
        if symbol not in self.portfolio.positions:
            return
        pos = self.portfolio.positions[symbol]
        self.broker.place_order(symbol, "SELL", pos.qty)
        pnl = self.portfolio.close_position(symbol, ltp) or 0

        icons = {"StopLoss": "🛑", "TrailingStop": "📉",
                 "ProfitTarget": "🎯", "Signal": "📊", "SquareOff": "⏰"}
        logger.info(f"{icons.get(reason,'📊')} EXIT {symbol} @ ₹{ltp:.2f} "
                    f"[{reason}] PnL=₹{pnl:+.0f}")
        _log_signal("SELL" if pnl >= 0 else "SL",
                    f"{reason}: {symbol} @ ₹{ltp:.2f}  P&L ₹{pnl:+.0f}")

        if reason == "StopLoss":
            alert_stop_loss(symbol, pos.qty, pos.entry_price, ltp, pnl)
        else:
            alert_trade_close(symbol, pos.qty, pos.entry_price, ltp, pnl, reason)
        self._peak_price.pop(symbol, None)

    # ── Per-symbol logic ──────────────────────

    def _process_symbol(self, symbol: str):
        try:
            candles = self.broker.get_historical(symbol, days=5)
        except Exception as e:
            logger.error(f"Candle fetch failed [{symbol}]: {e}")
            return

        if not candles:
            return

        ltp = candles[-1]["close"]
        self._ltp_map[symbol] = ltp

        if self._check_exits(symbol, ltp):
            return

        result      = get_signal(candles, symbol)
        in_position = symbol in self.portfolio.positions

        logger.debug(f"{symbol}: {result.strategy} → {result.signal} | {result.reason}")

        if result.signal == Signal.BUY and not in_position:
            if len(self.portfolio.positions) >= config.MAX_OPEN_TRADES:
                _log_signal("HOLD", f"{symbol}: max positions reached")
                return
            qty = compute_position_size(
                self.portfolio.available_capital, ltp,
                confidence=result.confidence
            )
            self.broker.place_order(symbol, "BUY", qty)
            self.portfolio.open_position(symbol, qty, ltp, side="LONG")
            self._peak_price[symbol] = ltp
            msg = (f"BUY {symbol}  {qty}qty @ ₹{ltp:.2f} "
                   f"[{result.strategy}]  conf={result.confidence:.0%}")
            logger.info(f"🟢 {msg}")
            _log_signal("BUY", msg)
            alert_trade_open(symbol, qty, ltp, result.rsi_val)

        elif result.signal == Signal.SELL and in_position:
            self._exit_position(symbol, ltp, "Signal")

        else:
            _log_signal("HOLD",
                        f"{symbol}: {result.signal} [{result.strategy}] ₹{ltp:.2f}")

    # ── Square off all ────────────────────────

    def _square_off_all(self):
        logger.info("⏰ Square-off: closing all positions")
        for symbol in list(self.portfolio.positions.keys()):
            try:
                ltp = self.broker.get_ltp(symbol)
                self._exit_position(symbol, ltp, "SquareOff")
            except Exception as e:
                logger.error(f"Square-off failed [{symbol}]: {e}")

    # ── Main loop ─────────────────────────────

    def run(self, dashboard: bool = True):
        interval_sec = _INTERVAL_SECONDS.get(config.TIMEFRAME, 300)

        if dashboard and _DASHBOARD:
            threading.Thread(target=_run_server, daemon=True).start()
            logger.info("Dashboard → http://localhost:5000")

        logger.info("=" * 55)
        logger.info(f"  Broker    : Angel One SmartAPI (free)")
        logger.info(f"  Mode      : {'PAPER' if config.PAPER_TRADING else 'LIVE'}")
        logger.info(f"  Strategy  : {config.ACTIVE_STRATEGY}")
        logger.info(f"  Timeframe : {config.TIMEFRAME}")
        logger.info(f"  Stop-Loss : {config.STOP_LOSS_PCT*100:.1f}%  "
                    f"Trailing: {'ON' if config.TRAILING_STOP else 'OFF'}  "
                    f"Target: {config.TARGET_PCT*100:.1f}%")
        logger.info(f"  Watchlist : {', '.join(config.WATCHLIST)}")
        logger.info("=" * 55)
        alert_bot_started()

        squared_off = False

        while True:
            now = datetime.now()

            if not _is_market_open():
                logger.info(f"Market closed ({now.strftime('%H:%M:%S')}). Waiting…")
                self._push_dashboard()
                time.sleep(60)
                squared_off = False
                self._equity_curve = [
                    {"t": now.strftime("%H:%M"), "v": config.INITIAL_CAPITAL}
                ]
                continue

            if _is_squareoff_time() and not squared_off:
                self._square_off_all()
                squared_off = True
                s = self.portfolio.summary()
                alert_squareoff(s["realised_pnl"], s["total_trades"], s["win_rate"])
                self.portfolio.print_summary()
                self.portfolio.print_trade_log()
                self._push_dashboard()
                time.sleep(60)
                continue

            if squared_off:
                time.sleep(60)
                continue

            logger.info(f"── Tick @ {now.strftime('%H:%M:%S')} "
                        f"[{config.ACTIVE_STRATEGY}] ──")

            for symbol in config.WATCHLIST:
                self._process_symbol(symbol)

            eq = self.portfolio.equity(self._ltp_map)
            self._equity_curve.append({"t": now.strftime("%H:%M"), "v": round(eq, 2)})

            unreal = self.portfolio.unrealised_pnl(self._ltp_map)
            real   = self.portfolio.total_pnl()
            logger.info(f"  Unrealised: ₹{unreal:+,.0f} | "
                        f"Realised: ₹{real:+,.0f} | "
                        f"Positions: {len(self.portfolio.positions)}")

            self._push_dashboard()
            time.sleep(interval_sec)
