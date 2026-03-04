"""
brokers/zerodha.py — Zerodha Kite Connect broker adapter
Handles login, quotes, placing/cancelling orders, portfolio fetch
"""

import json
import time
import threading
from datetime import datetime, timedelta
from kiteconnect import KiteConnect, KiteTicker
from core.config import get
from core.logger import log
from core.models import Order, db


class ZerodhaBroker:
    def __init__(self):
        self.api_key    = get('zerodha.api_key')
        self.api_secret = get('zerodha.api_secret')
        self.kite       = KiteConnect(api_key=self.api_key)
        self._token_set = False
        self._ticker    = None
        self._ltp_cache = {}          # symbol -> last traded price
        self._ltp_lock  = threading.Lock()

    # ── Auth ──────────────────────────────────────────────
    def get_login_url(self):
        return self.kite.login_url()

    def set_access_token(self, request_token: str):
        """Exchange request token for access token after OAuth redirect"""
        session = self.kite.generate_session(request_token, api_secret=self.api_secret)
        token = session['access_token']
        self.kite.set_access_token(token)
        self._token_set = True
        log.info(f"Zerodha access token set. User: {session.get('user_name', '')}")
        return token

    def load_token(self, token: str):
        self.kite.set_access_token(token)
        self._token_set = True

    def is_connected(self):
        try:
            self.kite.profile()
            return True
        except Exception:
            return False

    # ── Market Data ───────────────────────────────────────
    def get_quote(self, symbol: str, exchange: str = 'NSE') -> dict:
        """Returns dict with ltp, open, high, low, close, volume"""
        try:
            key = f"{exchange}:{symbol}"
            data = self.kite.quote([key])
            q = data[key]
            return {
                'symbol': symbol,
                'ltp':    q['last_price'],
                'open':   q['ohlc']['open'],
                'high':   q['ohlc']['high'],
                'low':    q['ohlc']['low'],
                'close':  q['ohlc']['close'],
                'volume': q['volume'],
                'change_pct': q.get('net_change', 0),
            }
        except Exception as e:
            log.error(f"Quote error {symbol}: {e}")
            return {}

    def get_historical(self, symbol: str, exchange: str = 'NSE',
                       interval: str = 'day', days: int = 200) -> list:
        """
        Returns list of OHLCV dicts sorted oldest→newest
        interval: 'day' | 'week' | 'month' | '60minute' | '15minute'
        """
        try:
            instrument = self._get_instrument_token(symbol, exchange)
            if not instrument:
                return []

            to_dt   = datetime.now()
            from_dt = to_dt - timedelta(days=days)

            data = self.kite.historical_data(
                instrument_token=instrument,
                from_date=from_dt,
                to_date=to_dt,
                interval=interval,
                continuous=False,
            )
            return [
                {
                    'date':   d['date'],
                    'open':   d['open'],
                    'high':   d['high'],
                    'low':    d['low'],
                    'close':  d['close'],
                    'volume': d['volume'],
                }
                for d in data
            ]
        except Exception as e:
            log.error(f"Historical data error {symbol}: {e}")
            return []

    def _get_instrument_token(self, symbol: str, exchange: str = 'NSE'):
        """Lookup instrument token (cached per session)"""
        if not hasattr(self, '_instruments'):
            self._instruments = {}
        key = f"{exchange}:{symbol}"
        if key in self._instruments:
            return self._instruments[key]
        try:
            instruments = self.kite.instruments(exchange)
            for inst in instruments:
                tok_key = f"{exchange}:{inst['tradingsymbol']}"
                self._instruments[tok_key] = inst['instrument_token']
            return self._instruments.get(key)
        except Exception as e:
            log.error(f"Instrument lookup error: {e}")
            return None

    # ── Orders ────────────────────────────────────────────
    def place_market_order(self, symbol: str, side: str, quantity: int,
                           exchange: str = 'NSE') -> str:
        """
        Place market order. side = 'BUY' | 'SELL'
        Returns broker order ID or raises exception
        """
        kite_side = self.kite.TRANSACTION_TYPE_BUY if side == 'BUY' else self.kite.TRANSACTION_TYPE_SELL

        order_id = self.kite.place_order(
            variety=self.kite.VARIETY_REGULAR,
            exchange=exchange,
            tradingsymbol=symbol,
            transaction_type=kite_side,
            quantity=quantity,
            product=self.kite.PRODUCT_CNC,          # CNC = delivery (swing trade)
            order_type=self.kite.ORDER_TYPE_MARKET,
        )

        log.info(f"Order placed: {side} {quantity} {exchange}:{symbol} → order_id={order_id}")
        return str(order_id)

    def place_limit_order(self, symbol: str, side: str, quantity: int,
                          price: float, exchange: str = 'NSE') -> str:
        kite_side = self.kite.TRANSACTION_TYPE_BUY if side == 'BUY' else self.kite.TRANSACTION_TYPE_SELL
        order_id = self.kite.place_order(
            variety=self.kite.VARIETY_REGULAR,
            exchange=exchange,
            tradingsymbol=symbol,
            transaction_type=kite_side,
            quantity=quantity,
            price=round(price, 2),
            product=self.kite.PRODUCT_CNC,
            order_type=self.kite.ORDER_TYPE_LIMIT,
        )
        log.info(f"Limit order: {side} {quantity} {symbol} @ {price} → {order_id}")
        return str(order_id)

    def cancel_order(self, order_id: str):
        try:
            self.kite.cancel_order(variety=self.kite.VARIETY_REGULAR, order_id=order_id)
            log.info(f"Order cancelled: {order_id}")
        except Exception as e:
            log.error(f"Cancel order error {order_id}: {e}")

    def get_order_status(self, order_id: str) -> dict:
        try:
            orders = self.kite.orders()
            for o in orders:
                if str(o['order_id']) == str(order_id):
                    return {
                        'status':       o['status'],
                        'filled_qty':   o['filled_quantity'],
                        'average_price': o['average_price'],
                    }
        except Exception as e:
            log.error(f"Order status error {order_id}: {e}")
        return {}

    # ── Portfolio ─────────────────────────────────────────
    def get_portfolio(self) -> list:
        """Returns list of holdings from Zerodha"""
        try:
            holdings = self.kite.holdings()
            return [
                {
                    'symbol':        h['tradingsymbol'],
                    'exchange':      h['exchange'],
                    'quantity':      h['quantity'],
                    'avg_price':     h['average_price'],
                    'ltp':           h['last_price'],
                    'pnl':           h['pnl'],
                    'day_change_pct': h.get('day_change_percentage', 0),
                }
                for h in holdings if h['quantity'] > 0
            ]
        except Exception as e:
            log.error(f"Portfolio fetch error: {e}")
            return []

    def get_funds(self) -> dict:
        try:
            funds = self.kite.margins()
            equity = funds.get('equity', {})
            return {
                'available': equity.get('available', {}).get('live_balance', 0),
                'used':      equity.get('utilised', {}).get('debits', 0),
            }
        except Exception as e:
            log.error(f"Funds error: {e}")
            return {'available': 0, 'used': 0}

    def is_market_open(self) -> bool:
        """Check if NSE is currently open"""
        now = datetime.now()
        if now.weekday() >= 5:   # Saturday/Sunday
            return False
        market_open  = now.replace(hour=9,  minute=15, second=0, microsecond=0)
        market_close = now.replace(hour=15, minute=30, second=0, microsecond=0)
        return market_open <= now <= market_close
