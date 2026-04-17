# ─────────────────────────────────────────────
#  broker/kite_broker.py
#  Wraps KiteConnect.  PAPER_TRADING=True means
#  orders never hit the exchange.
# ─────────────────────────────────────────────

import logging
from datetime import datetime, timedelta
from kiteconnect import KiteConnect
import config

logger = logging.getLogger(__name__)


class PaperOrder:
    _counter = 1

    def __init__(self, symbol, side, qty, price):
        self.order_id   = f"PAPER-{PaperOrder._counter:04d}"
        self.symbol     = symbol
        self.side       = side          # "BUY" | "SELL"
        self.qty        = qty
        self.price      = price
        self.timestamp  = datetime.now()
        PaperOrder._counter += 1

    def __repr__(self):
        return (f"PaperOrder({self.order_id} | {self.side} "
                f"{self.qty}x{self.symbol} @ ₹{self.price:.2f})")


class KiteBroker:
    """
    Thin wrapper around KiteConnect.
    All order methods are no-ops when PAPER_TRADING=True.
    """

    def __init__(self):
        self.kite = KiteConnect(api_key=config.KITE_API_KEY)
        self._paper_orders: list[PaperOrder] = []

    # ── Auth ──────────────────────────────────

    def get_login_url(self) -> str:
        return self.kite.login_url()

    def set_access_token(self, request_token: str):
        data = self.kite.generate_session(
            request_token, api_secret=config.KITE_API_SECRET
        )
        config.ACCESS_TOKEN = data["access_token"]
        self.kite.set_access_token(config.ACCESS_TOKEN)
        logger.info("Access token set successfully.")

    def load_token(self, token: str):
        """Use a previously saved token (e.g., from file)."""
        config.ACCESS_TOKEN = token
        self.kite.set_access_token(token)

    # ── Market Data ───────────────────────────

    def get_ltp(self, symbol: str) -> float:
        """Last traded price for an NSE symbol."""
        instrument = f"NSE:{symbol}"
        data = self.kite.ltp([instrument])
        return data[instrument]["last_price"]

    def get_historical(self, instrument_token: int,
                       interval: str = "5minute",
                       days: int = 5) -> list[dict]:
        to_date   = datetime.now()
        from_date = to_date - timedelta(days=days)
        candles   = self.kite.historical_data(
            instrument_token, from_date, to_date, interval
        )
        return candles   # list of {date, open, high, low, close, volume}

    def get_instrument_token(self, symbol: str) -> int:
        instruments = self.kite.instruments("NSE")
        for inst in instruments:
            if inst["tradingsymbol"] == symbol:
                return inst["instrument_token"]
        raise ValueError(f"Instrument not found: {symbol}")

    # ── Orders ────────────────────────────────

    def place_order(self, symbol: str, side: str,
                    qty: int, order_type: str = "MARKET",
                    price: float = 0.0) -> str:
        ltp = self.get_ltp(symbol)
        exec_price = price if price else ltp

        if config.PAPER_TRADING:
            order = PaperOrder(symbol, side, qty, exec_price)
            self._paper_orders.append(order)
            logger.info(f"[PAPER] {order}")
            return order.order_id

        # Live order
        kite_side = (self.kite.TRANSACTION_TYPE_BUY if side == "BUY"
                     else self.kite.TRANSACTION_TYPE_SELL)
        order_id = self.kite.place_order(
            variety    = self.kite.VARIETY_REGULAR,
            exchange   = self.kite.EXCHANGE_NSE,
            tradingsymbol  = symbol,
            transaction_type = kite_side,
            quantity   = qty,
            product    = self.kite.PRODUCT_MIS,   # intraday
            order_type = (self.kite.ORDER_TYPE_MARKET
                          if order_type == "MARKET"
                          else self.kite.ORDER_TYPE_LIMIT),
            price      = price if order_type == "LIMIT" else None,
        )
        logger.info(f"[LIVE] {side} {qty}x{symbol} → order_id={order_id}")
        return order_id

    def get_paper_orders(self) -> list[PaperOrder]:
        return self._paper_orders
