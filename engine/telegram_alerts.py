# ─────────────────────────────────────────────
#  engine/telegram_alerts.py
#  Send trade notifications via Telegram bot.
#
#  Setup:
#  1. Message @BotFather on Telegram → /newbot
#  2. Copy the token into config.TELEGRAM_TOKEN
#  3. Message your bot once, then run:
#       python -c "from engine.telegram_alerts import get_chat_id; get_chat_id()"
#  4. Copy the chat_id into config.TELEGRAM_CHAT_ID
#  5. Set config.TELEGRAM_ENABLED = True
# ─────────────────────────────────────────────

import urllib.request
import urllib.parse
import json
import logging
import config

logger = logging.getLogger(__name__)

_BASE = f"https://api.telegram.org/bot{config.TELEGRAM_TOKEN}"


def _send(text: str):
    if not config.TELEGRAM_ENABLED:
        return
    try:
        payload = json.dumps({
            "chat_id": config.TELEGRAM_CHAT_ID,
            "text"   : text,
            "parse_mode": "HTML",
        }).encode()
        req = urllib.request.Request(
            f"{_BASE}/sendMessage",
            data    = payload,
            headers = {"Content-Type": "application/json"},
        )
        urllib.request.urlopen(req, timeout=5)
    except Exception as e:
        logger.warning(f"Telegram send failed: {e}")


def get_chat_id():
    """Helper to find your chat_id. Run once after messaging your bot."""
    url = f"{_BASE}/getUpdates"
    with urllib.request.urlopen(url, timeout=5) as r:
        data = json.loads(r.read())
    for update in data.get("result", []):
        msg = update.get("message", {})
        cid = msg.get("chat", {}).get("id")
        usr = msg.get("from", {}).get("username", "?")
        if cid:
            print(f"Chat ID: {cid}  (from @{usr})")
            return cid
    print("No messages found. Send your bot a message first.")


# ── Alert helpers ─────────────────────────────

def alert_bot_started():
    mode = "📝 PAPER" if config.PAPER_TRADING else "🔴 LIVE"
    _send(
        f"<b>🤖 Trading Bot Started</b>\n"
        f"Mode: {mode}\n"
        f"Strategy: EMA({config.FAST_MA}) × EMA({config.SLOW_MA})\n"
        f"RSI Filter: {'ON' if config.RSI_FILTER else 'OFF'} "
        f"(overbought ≥ {config.RSI_OVERBOUGHT})\n"
        f"Watchlist: {', '.join(config.WATCHLIST)}"
    )


def alert_trade_open(symbol: str, qty: int, price: float, rsi: float = 0):
    _send(
        f"<b>🟢 BUY — {symbol}</b>\n"
        f"Qty: {qty}  |  Price: ₹{price:.2f}\n"
        f"Investment: ₹{qty * price:,.0f}\n"
        f"RSI: {rsi:.1f}"
    )


def alert_trade_close(symbol: str, qty: int,
                      entry: float, exit_price: float,
                      pnl: float, reason: str = "Signal"):
    emoji = "✅" if pnl >= 0 else "🔴"
    _send(
        f"<b>{emoji} SELL — {symbol}</b>\n"
        f"Qty: {qty}  |  Entry: ₹{entry:.2f}  →  Exit: ₹{exit_price:.2f}\n"
        f"P&L: ₹{pnl:+,.2f}\n"
        f"Reason: {reason}"
    )


def alert_stop_loss(symbol: str, qty: int,
                    entry: float, exit_price: float, pnl: float):
    _send(
        f"<b>🛑 STOP-LOSS HIT — {symbol}</b>\n"
        f"Qty: {qty}  |  Entry: ₹{entry:.2f}  →  Exit: ₹{exit_price:.2f}\n"
        f"Loss: ₹{pnl:+,.2f}"
    )


def alert_squareoff(realised_pnl: float, trades: int, win_rate: float):
    emoji = "📈" if realised_pnl >= 0 else "📉"
    _send(
        f"<b>{emoji} Day Complete — Square Off Done</b>\n"
        f"Realised P&L: ₹{realised_pnl:+,.2f}\n"
        f"Trades: {trades}  |  Win Rate: {win_rate:.1f}%"
    )


def alert_rsi_blocked(symbol: str, rsi: float):
    _send(
        f"<b>⚠️ RSI Filter Blocked BUY — {symbol}</b>\n"
        f"RSI: {rsi:.1f} ≥ overbought threshold {config.RSI_OVERBOUGHT}"
    )
