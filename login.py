#!/usr/bin/env python3
# ─────────────────────────────────────────────
#  login.py  –  Angel One daily login
#
#  Angel One's TOTP-based auth is FULLY AUTOMATED
#  — no browser, no manual copy-paste needed.
#  Run once at startup, or let main.py call it.
# ─────────────────────────────────────────────

import json, os, sys
from broker.angel_broker import AngelBroker, TOKEN_FILE


def login(force: bool = False) -> AngelBroker:
    broker = AngelBroker()

    if not force:
        if broker.try_load_saved_token():
            print("✅ Reusing today's saved token. No login needed.")
            return broker

    print("\n" + "═" * 50)
    print("  Angel One SmartAPI — Daily Login")
    print("═" * 50)
    print("Logging in automatically via TOTP…")

    try:
        broker.login()
        print("✅ Login successful!\n")
    except Exception as e:
        print(f"\n❌ Login failed: {e}")
        print("\nCheck your config.py:")
        print("  ANGEL_CLIENT_ID  — your Angel One client ID (e.g. A123456)")
        print("  ANGEL_PASSWORD   — your 4-digit trading PIN")
        print("  ANGEL_TOTP_KEY   — the secret key from TOTP QR code setup")
        print("  ANGEL_API_KEY    — from smartapi.angelbroking.com")
        sys.exit(1)

    return broker


if __name__ == "__main__":
    login(force="--force" in sys.argv)
