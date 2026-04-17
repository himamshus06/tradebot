# ─────────────────────────────────────────────
#  dashboard/server.py
#  Lightweight Flask API that the dashboard polls.
#  Run alongside the bot: python dashboard/server.py
# ─────────────────────────────────────────────

import json
import threading
from datetime import datetime
from flask import Flask, jsonify, send_from_directory
import os, sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import config

app = Flask(__name__, static_folder="static")

# Shared state — the TradingEngine writes here, dashboard reads it
_state = {
    "mode"          : "PAPER" if config.PAPER_TRADING else "LIVE",
    "capital_start" : config.INITIAL_CAPITAL,
    "capital_avail" : config.INITIAL_CAPITAL,
    "realised_pnl"  : 0.0,
    "unrealised_pnl": 0.0,
    "positions"     : {},   # symbol → {qty, entry_price, ltp, pnl}
    "trades"        : [],   # completed trades
    "equity_curve"  : [{"t": datetime.now().strftime("%H:%M"), "v": config.INITIAL_CAPITAL}],
    "last_tick"     : "—",
    "signals"       : [],   # recent signal log
}
_lock = threading.Lock()


def update_state(patch: dict):
    with _lock:
        _state.update(patch)


def get_state() -> dict:
    with _lock:
        return dict(_state)


@app.route("/api/state")
def api_state():
    return jsonify(get_state())


@app.route("/")
def index():
    return send_from_directory("static", "index.html")


def run_server(host="0.0.0.0", port=5000):
    app.run(host=host, port=port, debug=False, use_reloader=False)


if __name__ == "__main__":
    run_server()
