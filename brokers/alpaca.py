"""
brokers/alpaca.py — Alpaca Markets adapter for US stocks
Paper trading by default; change base_url in config for live
"""

import alpaca_trade_api as tradeapi
from datetime import datetime, timedelta
import pandas as pd
from core.config import get
from core.logger import log


class AlpacaBroker:
    def __init__(self):
        self.api = tradeapi.REST(
            key_id=get('alpaca.api_key'),
            secret_key=get('alpaca.secret_key'),
            base_url=get('alpaca.base_url', 'https://paper-api.alpaca.markets'),
            api_version='v2',
        )

    def is_connected(self):
        try:
            self.api.get_account()
            return True
        except Exception:
            return False

    # ── Market Data ───────────────────────────────────────
    def get_quote(self, symbol: str) -> dict:
        try:
            trade  = self.api.get_latest_trade(symbol)
            bar    = self.api.get_latest_bar(symbol)
            return {
                'symbol': symbol,
                'ltp':    trade.price,
                'open':   bar.o,
                'high':   bar.h,
                'low':    bar.l,
                'close':  bar.c,
                'volume': bar.v,
            }
        except Exception as e:
            log.error(f"Alpaca quote error {symbol}: {e}")
            return {}

    def get_historical(self, symbol: str, interval: str = '1Day',
                       days: int = 200) -> list:
        """
        interval: '1Day' | '1Week' | '1Hour'
        Returns list of OHLCV dicts oldest→newest
        """
        try:
            end   = datetime.now()
            start = end - timedelta(days=days)

            bars = self.api.get_bars(
                symbol,
                interval,
                start=start.strftime('%Y-%m-%d'),
                end=end.strftime('%Y-%m-%d'),
                adjustment='raw',
            ).df

            result = []
            for dt, row in bars.iterrows():
                result.append({
                    'date':   dt,
                    'open':   row['open'],
                    'high':   row['high'],
                    'low':    row['low'],
                    'close':  row['close'],
                    'volume': row['volume'],
                })
            return result
        except Exception as e:
            log.error(f"Alpaca historical error {symbol}: {e}")
            return []

    # ── Orders ────────────────────────────────────────────
    def place_market_order(self, symbol: str, side: str, quantity: int) -> str:
        try:
            order = self.api.submit_order(
                symbol=symbol,
                qty=quantity,
                side=side.lower(),
                type='market',
                time_in_force='day',
            )
            log.info(f"Alpaca order: {side} {quantity} {symbol} → {order.id}")
            return order.id
        except Exception as e:
            log.error(f"Alpaca order error {symbol}: {e}")
            raise

    def place_limit_order(self, symbol: str, side: str, quantity: int,
                          price: float) -> str:
        try:
            order = self.api.submit_order(
                symbol=symbol,
                qty=quantity,
                side=side.lower(),
                type='limit',
                limit_price=round(price, 2),
                time_in_force='gtc',
            )
            log.info(f"Alpaca limit: {side} {quantity} {symbol} @ {price} → {order.id}")
            return order.id
        except Exception as e:
            log.error(f"Alpaca limit order error {symbol}: {e}")
            raise

    def cancel_order(self, order_id: str):
        try:
            self.api.cancel_order(order_id)
        except Exception as e:
            log.error(f"Alpaca cancel error {order_id}: {e}")

    def get_order_status(self, order_id: str) -> dict:
        try:
            o = self.api.get_order(order_id)
            return {
                'status':        o.status,
                'filled_qty':    int(o.filled_qty or 0),
                'average_price': float(o.filled_avg_price or 0),
            }
        except Exception as e:
            log.error(f"Alpaca order status error: {e}")
            return {}

    # ── Portfolio ─────────────────────────────────────────
    def get_portfolio(self) -> list:
        try:
            positions = self.api.list_positions()
            return [
                {
                    'symbol':    p.symbol,
                    'exchange':  'US',
                    'quantity':  int(p.qty),
                    'avg_price': float(p.avg_entry_price),
                    'ltp':       float(p.current_price),
                    'pnl':       float(p.unrealized_pl),
                    'pnl_pct':   float(p.unrealized_plpc) * 100,
                }
                for p in positions
            ]
        except Exception as e:
            log.error(f"Alpaca portfolio error: {e}")
            return []

    def get_funds(self) -> dict:
        try:
            acct = self.api.get_account()
            return {
                'available': float(acct.buying_power),
                'portfolio_value': float(acct.portfolio_value),
            }
        except Exception as e:
            log.error(f"Alpaca funds error: {e}")
            return {'available': 0}

    def is_market_open(self) -> bool:
        try:
            clock = self.api.get_clock()
            return clock.is_open
        except Exception:
            return False
