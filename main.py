#!/usr/bin/env python3
"""
main.py — SwingBot Entry Point

Usage:
  python main.py            # Run full bot (scan + monitor + dashboard)
  python main.py --login    # Get Zerodha login URL only
  python main.py --scan     # Run one scan immediately and exit
  python main.py --check    # Run position check and exit
  python main.py --backtest # Backtest strategy on watchlist
"""

import sys
import time
import threading
import argparse
from core.config import get, load_config
from core.logger import log
from core.models import init_db


def parse_args():
    p = argparse.ArgumentParser(description='SwingBot — Swing Trading Automation')
    p.add_argument('--login',     action='store_true', help='Print Zerodha login URL')
    p.add_argument('--token',     type=str,            help='Set Zerodha access token directly')
    p.add_argument('--scan',      action='store_true', help='Run one scan cycle and exit')
    p.add_argument('--check',     action='store_true', help='Run position check and exit')
    p.add_argument('--summary',   action='store_true', help='Send daily summary and exit')
    p.add_argument('--no-dash',   action='store_true', help='Disable web dashboard')
    p.add_argument('--market',    type=str, default='both', choices=['india','us','both'])
    return p.parse_args()


def connect_brokers():
    """Connect to Zerodha and Alpaca"""
    zerodha = None
    alpaca  = None

    # ── Zerodha ─────────────────────────────────────────
    try:
        from brokers.zerodha import ZerodhaBroker
        zerodha = ZerodhaBroker()

        # Try loading saved token
        saved_token = get('zerodha.access_token', '')
        if saved_token:
            zerodha.load_token(saved_token)
            if zerodha.is_connected():
                log.info("✅ Zerodha connected")
            else:
                log.warning("⚠️  Zerodha token expired — please re-login")
                log.warning(f"   Login URL: {zerodha.get_login_url()}")
                zerodha = None
        else:
            log.warning("⚠️  Zerodha not configured — set access_token in config.yaml")
            log.warning(f"   Login URL: {zerodha.get_login_url()}")
            zerodha = None
    except Exception as e:
        log.error(f"Zerodha init error: {e}")

    # ── Alpaca ───────────────────────────────────────────
    try:
        from brokers.alpaca import AlpacaBroker
        alpaca = AlpacaBroker()
        if alpaca.is_connected():
            log.info("✅ Alpaca connected")
        else:
            log.warning("⚠️  Alpaca connection failed — check API keys")
            alpaca = None
    except Exception as e:
        log.error(f"Alpaca init error: {e}")

    return zerodha, alpaca


def main():
    args = parse_args()
    load_config()
    init_db()

    print("""
╔══════════════════════════════════════════════╗
║         SWINGBOT — Swing Trade Engine        ║
║   Zerodha (India) + Alpaca (US)             ║
╚══════════════════════════════════════════════╝
""")

    # ── Login only ───────────────────────────────────────
    if args.login:
        from brokers.zerodha import ZerodhaBroker
        z = ZerodhaBroker()
        print("\n📡 Zerodha Login URL:")
        print(z.get_login_url())
        print("\nAfter login, paste the 'request_token' from the redirect URL into config.yaml")
        print("Or run: python main.py --token YOUR_TOKEN")
        return

    if args.token:
        from brokers.zerodha import ZerodhaBroker
        z = ZerodhaBroker()
        token = z.set_access_token(args.token)
        print(f"\n✅ Access token set: {token[:20]}…")
        print("Copy this into config.yaml → zerodha.access_token")
        return

    # ── Connect brokers ──────────────────────────────────
    zerodha, alpaca = connect_brokers()

    if not zerodha and not alpaca:
        log.error("No brokers connected. Configure API keys in config.yaml and run --login for Zerodha.")
        print("\n⚠️  Running in DEMO MODE (no brokers connected)")
        print("   Orders will be logged but NOT placed")

    # ── Create engine ────────────────────────────────────
    from core.engine import SwingEngine
    engine = SwingEngine(zerodha_broker=zerodha, alpaca_broker=alpaca)

    # ── One-shot modes ───────────────────────────────────
    if args.scan:
        log.info(f"Running one-shot scan: {args.market}")
        engine.run_scan(args.market)
        return

    if args.check:
        log.info("Running one-shot position check")
        engine.run_position_check()
        return

    if args.summary:
        engine.daily_summary()
        return

    # ── Full bot mode ────────────────────────────────────
    log.info("Starting full bot mode")

    # Scheduler
    from core.scheduler import Scheduler
    scheduler = Scheduler(engine)
    scheduler.start()

    # Dashboard
    if not args.no_dash:
        host = get('dashboard.host', '0.0.0.0')
        port = get('dashboard.port', 8080)
        dash_thread = threading.Thread(
            target=lambda: __import__('dashboard.app', fromlist=['run_dashboard']).run_dashboard(
                engine=engine, host=host, port=port
            ),
            daemon=True,
        )
        dash_thread.start()
        log.info(f"Dashboard: http://localhost:{port}")

    # Startup alert
    engine.alerter.startup_alert()

    print(f"\n✅ SwingBot is running!")
    print(f"   Dashboard: http://localhost:{get('dashboard.port', 8080)}")
    print(f"   Logs:      {get('logging.file', 'logs/bot.log')}")
    print(f"   Press Ctrl+C to stop\n")

    try:
        while True:
            time.sleep(60)
    except KeyboardInterrupt:
        log.info("Bot stopped by user")
        scheduler.stop()
        print("\n👋 SwingBot stopped")


if __name__ == '__main__':
    main()
