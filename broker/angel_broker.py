# ─────────────────────────────────────────────
#  broker/angel_broker.py
#  Angel One SmartAPI wrapper — 100% free
#
#  What you get free:
#  ✅ Historical OHLCV candles (up to 1 year)
#  ✅ Live quotes / LTP
#  ✅ Order placement (market, limit, SL)
#  ✅ WebSocket live feed
#  ✅ Portfolio / holdings
#
#  Setup (one time):
#  1. Open demat at angelone.in (free)
#  2. Go to smartapi.angelbroking.com → Create App
#  3. Fill ANGEL_API_KEY, ANGEL_CLIENT_ID,
#     ANGEL_PASSWORD, ANGEL_TOTP_KEY in config.py
# ─────────────────────────────────────────────

import logging
import pyotp
import json
import os
from datetime import datetime, timedelta
from SmartApi import SmartConnect
import config

logger = logging.getLogger(__name__)

# Angel One interval strings
_INTERVAL_MAP = {
    "ONE_MINUTE"    : "ONE_MINUTE",
    "THREE_MINUTE"  : "THREE_MINUTE",
    "FIVE_MINUTE"   : "FIVE_MINUTE",
    "TEN_MINUTE"    : "TEN_MINUTE",
    "FIFTEEN_MINUTE": "FIFTEEN_MINUTE",
    "THIRTY_MINUTE" : "THIRTY_MINUTE",
    "ONE_HOUR"      : "ONE_HOUR",
    "ONE_DAY"       : "ONE_DAY",
    # aliases for convenience
    "1minute" : "ONE_MINUTE",
    "3minute" : "THREE_MINUTE",
    "5minute" : "FIVE_MINUTE",
    "15minute": "FIFTEEN_MINUTE",
    "30minute": "THIRTY_MINUTE",
    "60minute": "ONE_HOUR",
}

TOKEN_FILE = ".angel_token.json"


class PaperOrder:
    _counter = 1

    def __init__(self, symbol, side, qty, price):
        self.order_id  = f"PAPER-{PaperOrder._counter:04d}"
        self.symbol    = symbol
        self.side      = side
        self.qty       = qty
        self.price     = price
        self.timestamp = datetime.now()
        PaperOrder._counter += 1

    def __repr__(self):
        return (f"PaperOrder({self.order_id} | {self.side} "
                f"{self.qty}x{self.symbol} @ ₹{self.price:.2f})")


class AngelBroker:
    """
    Full broker abstraction over Angel One SmartAPI.
    Paper trading = no real orders placed.
    Live trading  = orders hit NSE via Angel One account.
    """

    def __init__(self):
        self.api   = SmartConnect(api_key=config.ANGEL_API_KEY)
        self._auth_data   = None
        self._symbol_map  : dict[str, str] = {}  # symbol → symboltoken
        self._paper_orders: list[PaperOrder] = []

    # ── Auth ──────────────────────────────────

    def login(self) -> dict:
        """
        Full login using client ID + trading PIN + TOTP.
        Angel One tokens last the full trading day (no mid-day expiry).
        Call this once at startup.
        """
        totp_code = pyotp.TOTP(config.ANGEL_TOTP_KEY).now()
        data = self.api.generateSession(
            config.ANGEL_CLIENT_ID,
            config.ANGEL_PASSWORD,
            totp_code,
        )
        if not data.get("status"):
            raise RuntimeError(f"Angel One login failed: {data.get('message')}")

        self._auth_data = data["data"]
        # Save token for potential reuse
        with open(TOKEN_FILE, "w") as f:
            json.dump({
                "jwtToken"    : self._auth_data["jwtToken"],
                "refreshToken": self._auth_data["refreshToken"],
                "date"        : datetime.now().date().isoformat(),
            }, f)

        logger.info(f"Angel One login successful. "
                    f"Client: {config.ANGEL_CLIENT_ID}")
        self._load_symbol_map()
        return self._auth_data

    def try_load_saved_token(self) -> bool:
        """Try to reuse today's saved token. Returns True if successful."""
        if not os.path.exists(TOKEN_FILE):
            return False
        with open(TOKEN_FILE) as f:
            saved = json.load(f)
        if saved.get("date") != datetime.now().date().isoformat():
            return False   # token is from a previous day
        try:
            self.api.setAccessToken(saved["jwtToken"])
            # Quick test — fetch profile
            profile = self.api.getProfile(saved["refreshToken"])
            if profile.get("status"):
                logger.info("Reusing saved Angel One token.")
                self._load_symbol_map()
                return True
        except Exception:
            pass
        return False

    def _load_symbol_map(self):
        """
        Build symbol → symboltoken map.
        SmartAPI needs a numeric token per instrument for historical data.
        We fetch the NSE instrument list once and cache it.
        """
        import urllib.request, csv, io
        # Angel One hosts a master CSV with all instruments
        url = ("https://margincalculator.angelbroking.com/OpenAPI_File/"
               "files/OpenAPIScripMaster.json")
        try:
            with urllib.request.urlopen(url, timeout=15) as r:
                instruments = json.loads(r.read())
            for inst in instruments:
                if inst.get("exch_seg") == "NSE" and inst.get("symbol"):
                    # Strip -EQ suffix for equity shares
                    sym = inst["symbol"].replace("-EQ", "")
                    self._symbol_map[sym] = inst["token"]
            logger.info(f"Loaded {len(self._symbol_map)} NSE instruments")
        except Exception as e:
            logger.error(f"Failed to load instrument master: {e}")

    def get_symbol_token(self, symbol: str) -> str:
        token = self._symbol_map.get(symbol)
        if not token:
            raise ValueError(
                f"Symbol '{symbol}' not found. "
                f"Check it's the exact NSE tradingsymbol (e.g. RELIANCE, not RELIANCE-EQ)"
            )
        return token

    # ── Market Data ───────────────────────────

    def get_ltp(self, symbol: str) -> float:
        """Last traded price."""
        token = self.get_symbol_token(symbol)
        data  = self.api.ltpData("NSE", symbol, token)
        if not data.get("status"):
            raise RuntimeError(f"LTP fetch failed for {symbol}: {data.get('message')}")
        return float(data["data"]["ltp"])

    def get_historical(self, symbol: str,
                       interval: str = None,
                       days: int = 5) -> list[dict]:
        """
        Fetch OHLCV candles for a symbol.
        Returns list of {date, open, high, low, close, volume}
        compatible with all strategy modules.
        """
        interval = interval or config.TIMEFRAME
        angel_interval = _INTERVAL_MAP.get(interval, interval)
        token     = self.get_symbol_token(symbol)

        to_date   = datetime.now()
        from_date = to_date - timedelta(days=days)

        params = {
            "exchange"   : "NSE",
            "symboltoken": token,
            "interval"   : angel_interval,
            "fromdate"   : from_date.strftime("%Y-%m-%d %H:%M"),
            "todate"     : to_date.strftime("%Y-%m-%d %H:%M"),
        }

        resp = self.api.getCandleData(params)
        if not resp.get("status"):
            raise RuntimeError(
                f"Historical data failed for {symbol}: {resp.get('message')}"
            )

        # Angel returns [[timestamp, open, high, low, close, volume], ...]
        candles = []
        for row in resp["data"]:
            candles.append({
                "date"  : datetime.strptime(row[0], "%Y-%m-%dT%H:%M:%S%z")
                          if isinstance(row[0], str) else row[0],
                "open"  : float(row[1]),
                "high"  : float(row[2]),
                "low"   : float(row[3]),
                "close" : float(row[4]),
                "volume": int(row[5]),
            })
        return candles

    def get_quote(self, symbol: str) -> dict:
        """Full quote with OHLC, volume, 52w high/low."""
        token = self.get_symbol_token(symbol)
        data  = self.api.ltpData("NSE", symbol, token)
        return data.get("data", {})

    # ── Orders ────────────────────────────────

    def place_order(self, symbol: str, side: str,
                    qty: int, order_type: str = "MARKET",
                    price: float = 0.0) -> str:
        ltp        = self.get_ltp(symbol)
        exec_price = price if price else ltp

        # ── Paper mode ────────────────────────
        if config.PAPER_TRADING:
            order = PaperOrder(symbol, side, qty, exec_price)
            self._paper_orders.append(order)
            logger.info(f"[PAPER] {order}")
            return order.order_id

        # ── Live mode ─────────────────────────
        token     = self.get_symbol_token(symbol)
        txn_type  = "BUY" if side == "BUY" else "SELL"
        ord_type  = "MARKET" if order_type == "MARKET" else "LIMIT"

        params = {
            "variety"        : "NORMAL",
            "tradingsymbol"  : symbol,
            "symboltoken"    : token,
            "transactiontype": txn_type,
            "exchange"       : "NSE",
            "ordertype"      : ord_type,
            "producttype"    : "INTRADAY",   # MIS equivalent
            "duration"       : "DAY",
            "quantity"       : str(qty),
            "price"          : str(round(price, 2)) if ord_type == "LIMIT" else "0",
            "triggerprice"   : "0",
        }

        resp = self.api.placeOrder(params)
        if not resp.get("status"):
            raise RuntimeError(
                f"Order failed for {symbol}: {resp.get('message')}"
            )
        order_id = resp["data"]["orderid"]
        logger.info(f"[LIVE] {side} {qty}x{symbol} @ ₹{exec_price:.2f} "
                    f"→ order_id={order_id}")
        return order_id

    def get_positions(self) -> list[dict]:
        """Fetch open positions from Angel One account."""
        data = self.api.position()
        return data.get("data") or []

    def get_order_book(self) -> list[dict]:
        data = self.api.orderBook()
        return data.get("data") or []

    def get_paper_orders(self) -> list[PaperOrder]:
        return self._paper_orders
