#!/usr/bin/env python3
# ─────────────────────────────────────────────
#  main.py  –  Entry point
#  Usage:
#    python main.py              # auto-login, run bot
#    python main.py --no-dash    # run without dashboard
#    python main.py --login      # force fresh login
# ─────────────────────────────────────────────

import sys
import logging
import config
from login import login
from engine.trader import TradingEngine

logging.basicConfig(
    level   = logging.INFO,
    format  = "%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt = "%H:%M:%S",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(config.LOG_FILE),
    ],
)

def main():
    force_login = "--login" in sys.argv
    show_dash   = "--no-dash" not in sys.argv

    broker = login(force=force_login)
    engine = TradingEngine(broker)
    engine.run(dashboard=show_dash)

if __name__ == "__main__":
    main()
