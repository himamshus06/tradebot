# ─────────────────────────────────────────────
#  config.py  –  Central configuration
#  Broker: Angel One SmartAPI (free)
# ─────────────────────────────────────────────

# ── Angel One SmartAPI Credentials ───────────
# Get these from: smartapi.angelbroking.com
# 1. Create account at angelone.in
# 2. Go to Smart API → Create App → copy below
ANGEL_API_KEY    = "your_api_key_here"       # from SmartAPI app
ANGEL_CLIENT_ID  = "your_client_id_here"     # your Angel One client ID (e.g. A123456)
ANGEL_PASSWORD   = "your_trading_pin_here"   # 4-digit trading PIN
ANGEL_TOTP_KEY   = "your_totp_secret_here"   # TOTP secret (from QR setup)

# ── Paper Trading Mode ────────────────────────
PAPER_TRADING    = True    # Set False ONLY when going live

# ── Capital & Risk ────────────────────────────
INITIAL_CAPITAL  = 1_00_000
RISK_PER_TRADE   = 0.02          # 2% of capital per trade
MAX_OPEN_TRADES  = 3
STOP_LOSS_PCT    = 0.01          # 1% hard stop-loss
TRAILING_STOP    = True
TRAILING_PCT     = 0.015         # trail 1.5% below peak
TARGET_PCT       = 0.03          # 3% profit target (0 = off)

# ── Strategy Selection ────────────────────────
# "MA_CROSSOVER" | "ORB" | "RSI_REVERSAL" | "VWAP" | "CONFLUENCE"
ACTIVE_STRATEGY  = "MA_CROSSOVER"   # start simple, switch to CONFLUENCE later

# ── MA Crossover ──────────────────────────────
FAST_MA  = 9
SLOW_MA  = 21

# ── ORB ───────────────────────────────────────
ORB_MINUTES  = 15
ORB_END_TIME = "09:30"

# ── RSI ───────────────────────────────────────
RSI_PERIOD     = 14
RSI_OVERSOLD   = 35
RSI_OVERBOUGHT = 65
RSI_FILTER     = True

# ── VWAP ──────────────────────────────────────
VWAP_BUFFER_PCT = 0.002

# ── Confluence ────────────────────────────────
CONFLUENCE_STRICT = False   # False = 2/3 agree, True = all 3

# ── Volume filter ─────────────────────────────
VOLUME_FILTER    = True
VOLUME_MA_PERIOD = 20

# ── Timeframe ─────────────────────────────────
# Options: ONE_MINUTE THREE_MINUTE FIVE_MINUTE TEN_MINUTE
#          FIFTEEN_MINUTE THIRTY_MINUTE ONE_HOUR ONE_DAY
TIMEFRAME = "FIVE_MINUTE"

# ── Watchlist (NSE symbols) ───────────────────
WATCHLIST = [
    "RELIANCE",
    "INFY",
    "TCS",
    "HDFCBANK",
    "ICICIBANK",
]

# ── Session Timings (IST) ─────────────────────
MARKET_OPEN  = "09:15"
MARKET_CLOSE = "15:30"
SQUARE_OFF   = "15:10"

# ── Telegram ──────────────────────────────────
TELEGRAM_ENABLED = False
TELEGRAM_TOKEN   = "your_bot_token_here"
TELEGRAM_CHAT_ID = "your_chat_id_here"

# ── Logging ───────────────────────────────────
LOG_FILE = "trading_bot.log"
