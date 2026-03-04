"""
core/engine.py — Main swing trading engine

Responsibilities:
  - Scan watchlist for buy signals (morning scan)
  - Monitor open positions for exits (afternoon check)
  - Place orders via broker adapters
  - Send alerts via Telegram
  - Record everything to database
"""

import json
from datetime import datetime, timedelta
from core.config import get
from core.logger import log
from core.models import Position, Order, db, init_db
from strategies.swing import SwingStrategy
from alerts.telegram import TelegramAlerter


class SwingEngine:
    def __init__(self, zerodha_broker=None, alpaca_broker=None):
        self.zerodha  = zerodha_broker
        self.alpaca   = alpaca_broker
        self.strategy = SwingStrategy()
        self.alerter  = TelegramAlerter()

        init_db()
        log.info("SwingEngine initialized")

    # ─── Morning Scan — find buy signals ─────────────────
    def run_scan(self, market: str = 'both'):
        """Run buy signal scan for watchlist"""
        log.info(f"=== Starting scan: market={market} ===")

        open_count = self._count_open_positions()
        max_pos    = get('risk.max_open_positions', 10)
        if open_count >= max_pos:
            log.info(f"Max positions reached ({open_count}/{max_pos}) — skipping scan")
            return

        if market in ('india', 'both'):
            self._scan_market('india')
        if market in ('us', 'both'):
            self._scan_market('us')

    def _scan_market(self, market: str):
        watchlist = get(f'watchlist.{market}', [])
        broker    = self.zerodha if market == 'india' else self.alpaca

        if not broker:
            log.warning(f"No broker for {market}")
            return

        log.info(f"Scanning {len(watchlist)} {market} stocks…")

        for symbol in watchlist:
            try:
                # Skip if already holding
                if self._has_open_position(symbol, market):
                    log.debug(f"{symbol}: already holding, skipping")
                    continue

                # Check position limit
                if self._count_open_positions() >= get('risk.max_open_positions', 10):
                    log.info("Position limit hit during scan")
                    break

                # Fetch historical data
                days     = 300
                interval = 'day' if market == 'india' else '1Day'
                ohlcv    = (broker.get_historical(symbol, interval=interval, days=days)
                            if market == 'india'
                            else broker.get_historical(symbol, interval='1Day', days=days))

                if not ohlcv or len(ohlcv) < 60:
                    log.debug(f"{symbol}: insufficient history ({len(ohlcv) if ohlcv else 0} bars)")
                    continue

                # Run strategy
                result = self.strategy.analyze(symbol, market, ohlcv)
                log.info(f"{symbol}: {result['signal']} | conf={result['confidence']:.2f} | {result['reason']}")

                # Act on strong BUY signals
                if result['signal'] == 'BUY' and result['confidence'] >= 0.65:
                    self._execute_buy(symbol, market, broker, result)

            except Exception as e:
                log.error(f"Scan error {symbol}: {e}")
                self.alerter.error_alert(f"Scan error {symbol}: {e}")

    # ─── Afternoon Check — monitor open positions ─────────
    def run_position_check(self):
        """Check all open positions for exits or alerts"""
        log.info("=== Position check starting ===")

        open_positions = self._get_open_positions()
        if not open_positions:
            log.info("No open positions to check")
            return

        for pos in open_positions:
            try:
                self._check_position(pos)
            except Exception as e:
                log.error(f"Position check error {pos.symbol}: {e}")
                self.alerter.error_alert(f"Position check error {pos.symbol}: {e}")

    def _check_position(self, pos: Position):
        broker   = self.zerodha if pos.market == 'india' else self.alpaca
        exchange = pos.exchange if pos.market == 'india' else None

        # Get current price
        quote = (broker.get_quote(pos.symbol, exchange)
                 if pos.market == 'india'
                 else broker.get_quote(pos.symbol))

        if not quote or not quote.get('ltp'):
            log.warning(f"{pos.symbol}: could not get quote")
            return

        current_price = quote['ltp']

        # Update highest price for trailing stop
        if not pos.highest_price or current_price > pos.highest_price:
            db.connect(reuse_if_open=True)
            pos.highest_price = current_price
            pos.save()
            db.close()

        # Min holding days check
        min_days = get('risk.min_holding_days', 1)
        held_days = (datetime.now() - pos.entry_date).days
        if held_days < min_days:
            log.debug(f"{pos.symbol}: held {held_days}d < min {min_days}d — skipping exit check")
            return

        # Get historical for indicator check
        days     = 200
        interval = 'day' if pos.market == 'india' else '1Day'
        ohlcv    = (broker.get_historical(pos.symbol, interval=interval, days=days)
                    if pos.market == 'india'
                    else broker.get_historical(pos.symbol, interval='1Day', days=days))

        # Check exit conditions
        decision = self.strategy.check_exit(
            symbol=pos.symbol,
            entry_price=pos.entry_price,
            current_price=current_price,
            highest_price=pos.highest_price or pos.entry_price,
            ohlcv=ohlcv or [],
        )

        pnl_pct = decision.get('pnl_pct', 0)
        log.info(f"{pos.symbol}: {decision['action']} | {decision['reason']} | pnl={pnl_pct:+.1f}%")

        if decision['action'] == 'SELL':
            self._execute_sell(pos, broker, current_price, decision['reason'])

        elif decision['action'] == 'ALERT' and not pos.alerted:
            # Send loss alert — human decides
            self.alerter.loss_alert(
                symbol=pos.symbol,
                market=pos.market,
                entry_price=pos.entry_price,
                current_price=current_price,
                pnl_pct=pnl_pct,
                quantity=pos.quantity,
            )
            db.connect(reuse_if_open=True)
            pos.alerted = True
            pos.status  = 'holding_loss'
            pos.save()
            db.close()

        # Profit target notification (first time)
        elif pnl_pct >= get('risk.profit_target_pct', 15) and not pos.notes:
            self.alerter.profit_target_alert(pos.symbol, pos.market, current_price, pnl_pct)
            db.connect(reuse_if_open=True)
            pos.notes = f"profit_target_hit:{datetime.now().isoformat()}"
            pos.save()
            db.close()

    # ─── Order execution ──────────────────────────────────
    def _execute_buy(self, symbol: str, market: str, broker, signal: dict):
        try:
            # Get current price
            exchange = 'NSE' if market == 'india' else None
            quote    = (broker.get_quote(symbol, exchange)
                        if market == 'india' else broker.get_quote(symbol))
            if not quote:
                return
            price = quote['ltp']

            # Calculate quantity
            capital  = get(f'risk.capital_per_trade_{"inr" if market=="india" else "usd"}', 20000)
            quantity = max(1, int(capital / price))

            # Check available funds
            funds = broker.get_funds()
            avail = funds.get('available', 0)
            needed = price * quantity
            if avail < needed:
                log.warning(f"Insufficient funds for {symbol}: need {needed:.0f}, have {avail:.0f}")
                return

            # Place order
            order_id = (
                broker.place_market_order(symbol, 'BUY', quantity, exchange)
                if market == 'india'
                else broker.place_market_order(symbol, 'BUY', quantity)
            )

            # Record position
            db.connect(reuse_if_open=True)
            pos = Position.create(
                symbol=symbol,
                market=market,
                exchange=exchange or 'US',
                entry_price=price,
                quantity=quantity,
                entry_order_id=order_id,
                status='open',
            )
            Order.create(
                symbol=symbol,
                market=market,
                side='BUY',
                order_type='MARKET',
                quantity=quantity,
                price=price,
                status='filled',
                broker_order_id=order_id,
                filled_price=price,
                filled_qty=quantity,
                position=pos.id,
            )
            db.close()

            # Alert
            self.alerter.buy_alert(
                symbol=symbol,
                market=market,
                price=price,
                quantity=quantity,
                confidence=signal['confidence'],
                reason=signal['reason'],
                order_id=order_id,
            )
            log.info(f"✅ BUY executed: {quantity} {symbol} @ {price:.2f} | order={order_id}")

        except Exception as e:
            log.error(f"Buy execution error {symbol}: {e}")
            self.alerter.error_alert(f"Buy error {symbol}: {e}")

    def _execute_sell(self, pos: Position, broker, current_price: float, reason: str):
        try:
            exchange = pos.exchange if pos.market == 'india' else None
            order_id = (
                broker.place_market_order(pos.symbol, 'SELL', pos.quantity, exchange)
                if pos.market == 'india'
                else broker.place_market_order(pos.symbol, 'SELL', pos.quantity)
            )

            pnl     = (current_price - pos.entry_price) * pos.quantity
            pnl_pct = ((current_price - pos.entry_price) / pos.entry_price) * 100

            # Close position in DB
            db.connect(reuse_if_open=True)
            pos.exit_price   = current_price
            pos.exit_date    = datetime.now()
            pos.exit_order_id = order_id
            pos.exit_reason  = reason
            pos.status       = 'closed'
            pos.save()

            Order.create(
                symbol=pos.symbol,
                market=pos.market,
                side='SELL',
                order_type='MARKET',
                quantity=pos.quantity,
                price=current_price,
                status='filled',
                broker_order_id=order_id,
                filled_price=current_price,
                filled_qty=pos.quantity,
                position=pos.id,
            )
            db.close()

            # Alert
            self.alerter.sell_alert(
                symbol=pos.symbol,
                market=pos.market,
                price=current_price,
                quantity=pos.quantity,
                pnl=pnl,
                pnl_pct=pnl_pct,
                reason=reason,
                order_id=order_id,
            )
            log.info(f"✅ SELL executed: {pos.symbol} @ {current_price:.2f} | pnl={pnl:+.0f} ({pnl_pct:+.1f}%)")

        except Exception as e:
            log.error(f"Sell execution error {pos.symbol}: {e}")
            self.alerter.error_alert(f"Sell error {pos.symbol}: {e}")

    # ─── Manual commands (from Telegram) ─────────────────
    def force_sell(self, symbol: str):
        """Manually sell a position (from Telegram command)"""
        pos = self._get_open_position(symbol)
        if not pos:
            log.warning(f"force_sell: no open position for {symbol}")
            return False
        broker = self.zerodha if pos.market == 'india' else self.alpaca
        quote  = (broker.get_quote(symbol, pos.exchange)
                  if pos.market == 'india' else broker.get_quote(symbol))
        if quote:
            self._execute_sell(pos, broker, quote['ltp'], 'Manual sell via Telegram')
            return True
        return False

    def daily_summary(self):
        """Send daily P&L summary"""
        try:
            z_portfolio = self.zerodha.get_portfolio()  if self.zerodha else []
            a_portfolio = self.alpaca.get_portfolio()   if self.alpaca  else []

            india_pnl = sum(p.get('pnl', 0) for p in z_portfolio)
            us_pnl    = sum(p.get('pnl', 0) for p in a_portfolio)

            # Enrich with pnl_pct
            for p in z_portfolio:
                if p['avg_price'] > 0:
                    p['pnl_pct'] = ((p['ltp'] - p['avg_price']) / p['avg_price']) * 100
            for p in a_portfolio:
                if p['avg_price'] > 0:
                    p['pnl_pct'] = ((p['ltp'] - p['avg_price']) / p['avg_price']) * 100

            self.alerter.daily_summary(z_portfolio, a_portfolio, india_pnl, us_pnl)
        except Exception as e:
            log.error(f"Daily summary error: {e}")

    # ─── DB helpers ───────────────────────────────────────
    def _has_open_position(self, symbol: str, market: str) -> bool:
        db.connect(reuse_if_open=True)
        exists = Position.select().where(
            Position.symbol == symbol,
            Position.market == market,
            Position.status.in_(['open', 'holding_loss']),
        ).exists()
        db.close()
        return exists

    def _get_open_position(self, symbol: str):
        db.connect(reuse_if_open=True)
        try:
            return Position.get(
                (Position.symbol == symbol) &
                (Position.status.in_(['open', 'holding_loss']))
            )
        except Position.DoesNotExist:
            return None
        finally:
            db.close()

    def _get_open_positions(self) -> list:
        db.connect(reuse_if_open=True)
        positions = list(Position.select().where(
            Position.status.in_(['open', 'holding_loss'])
        ))
        db.close()
        return positions

    def _count_open_positions(self) -> int:
        db.connect(reuse_if_open=True)
        count = Position.select().where(
            Position.status.in_(['open', 'holding_loss'])
        ).count()
        db.close()
        return count
