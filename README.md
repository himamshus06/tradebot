# 📈 Intraday Trading Bot — Zerodha + MA Crossover

A **paper trading** bot for Indian equities using the Zerodha Kite API,
EMA crossover strategy, and a clean virtual P&L tracker.

---

## Project Structure

```
trading_bot/
├── config.py                 ← All settings (edit this first)
├── main.py                   ← Entry point
├── login.py                  ← Daily authentication helper
├── requirements.txt
│
├── broker/
│   └── kite_broker.py        ← Kite API wrapper + paper order engine
│
├── strategy/
│   └── ma_crossover.py       ← EMA crossover signal generation
│
└── engine/
    ├── trader.py             ← Main trading loop
    └── portfolio.py          ← Virtual position & P&L tracking
```

---

## Quick Start

### 1. Install dependencies
```bash
pip install -r requirements.txt
```

### 2. Set up Zerodha API credentials
1. Go to [kite.trade/developers](https://kite.trade/developers)
2. Create an app → get your **API Key** and **API Secret**
3. Set your redirect URL to `http://localhost` (or any URL you control)
4. Paste them into `config.py`:
   ```python
   KITE_API_KEY    = "xxxxxxxxxxxx"
   KITE_API_SECRET = "xxxxxxxxxxxx"
   ```

### 3. First-time login (run every trading day)
```bash
python main.py --login
```
- Opens your browser to Zerodha's login page
- After login, copy the `request_token` from the redirect URL
- Paste it into the terminal → token is saved to `.access_token`

### 4. Run the bot
```bash
python main.py
```

The bot will:
- Wait if market is closed
- Scan your watchlist every 5 minutes
- Generate BUY/SELL signals from EMA(9) × EMA(21)
- Log all (virtual) trades to `trading_bot.log`
- Square off all positions at 15:10 IST
- Print a full P&L summary at end of day

---

## Configuration (`config.py`)

| Setting | Default | Description |
|---|---|---|
| `PAPER_TRADING` | `True` | **Keep True** until strategy is proven |
| `INITIAL_CAPITAL` | ₹1,00,000 | Virtual capital |
| `RISK_PER_TRADE` | 2% | % of capital risked per trade |
| `MAX_OPEN_TRADES` | 3 | Max simultaneous positions |
| `FAST_MA` | 9 | Fast EMA period |
| `SLOW_MA` | 21 | Slow EMA period |
| `TIMEFRAME` | `5minute` | Candle interval |
| `WATCHLIST` | 5 NSE stocks | Symbols to scan |

---

## Strategy Logic

```
BUY  when EMA(9) crosses ABOVE EMA(21)
SELL when EMA(9) crosses BELOW EMA(21)  ← also exits existing long
```

Position size = `(capital × risk%) / LTP`

---

## Going Live

When you're confident in your results:
1. Set `PAPER_TRADING = False` in `config.py`
2. Ensure your Zerodha account has MIS (intraday) margin enabled
3. Start with minimal quantity — the bot uses MIS product type

> ⚠️ **Disclaimer**: This is for educational purposes. Test thoroughly in
> paper mode before risking real capital. Past performance ≠ future results.

---

## Next Steps to Build On

- [ ] Add stop-loss per position (e.g. 1% below entry)
- [ ] Add RSI filter (only buy when RSI < 60)
- [ ] Add backtesting module using historical data
- [ ] Add Telegram alerts for trades
- [ ] Add a web dashboard for live P&L monitoring
