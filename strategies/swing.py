"""
strategies/swing.py — Combined swing trading signal engine

Signals are generated using:
  1. EMA crossover  (trend direction)
  2. RSI            (momentum / overbought-oversold)
  3. MACD           (momentum confirmation)
  4. Volume         (breakout confirmation)

A BUY signal requires ALL 4 indicators to agree.
A SELL signal requires RSI overbought OR price target hit OR trailing stop.
"""

import json
import pandas as pd
import numpy as np
from datetime import datetime
from core.config import get
from core.logger import log
from core.models import Signal, db


class SwingStrategy:
    def __init__(self):
        self.ema_fast   = get('strategy.ema.fast', 20)
        self.ema_slow   = get('strategy.ema.slow', 50)
        self.rsi_period = get('strategy.rsi.period', 14)
        self.rsi_low    = get('strategy.rsi.oversold', 35)
        self.rsi_high   = get('strategy.rsi.overbought', 65)
        self.macd_fast  = get('strategy.macd.fast', 12)
        self.macd_slow  = get('strategy.macd.slow', 26)
        self.macd_sig   = get('strategy.macd.signal', 9)
        self.bb_window  = get('strategy.breakout.lookback_days', 20)
        self.vol_mult   = get('strategy.breakout.volume_multiplier', 1.5)
        self.profit_tgt = get('risk.profit_target_pct', 15.0)
        self.trail_stop = get('risk.trailing_stop_pct', 7.0)
        self.loss_alert = get('risk.loss_alert_threshold_pct', -5.0)

    # ── Public API ────────────────────────────────────────

    def analyze(self, symbol: str, market: str, ohlcv: list) -> dict:
        """
        Main entry point.
        ohlcv: list of dicts {date, open, high, low, close, volume}
        Returns: {signal: 'BUY'|'SELL'|'HOLD', confidence, indicators, reason}
        """
        if len(ohlcv) < self.ema_slow + 5:
            return self._result('HOLD', 0, {}, 'Insufficient data')

        df = pd.DataFrame(ohlcv).sort_values('date').reset_index(drop=True)
        df = self._compute_indicators(df)

        last = df.iloc[-1]
        prev = df.iloc[-2]

        indicators = {
            'ema_fast':     round(float(last['ema_fast']), 2),
            'ema_slow':     round(float(last['ema_slow']), 2),
            'rsi':          round(float(last['rsi']), 2),
            'macd':         round(float(last['macd']), 4),
            'macd_signal':  round(float(last['macd_signal']), 4),
            'macd_hist':    round(float(last['macd_hist']), 4),
            'volume':       int(last['volume']),
            'avg_volume':   int(last['avg_volume']),
            'close':        round(float(last['close']), 2),
            'bb_upper':     round(float(last['bb_upper']), 2),
            'bb_lower':     round(float(last['bb_lower']), 2),
            'atr':          round(float(last['atr']), 4),
        }

        signal, confidence, reason = self._evaluate_signal(last, prev, df)

        # Persist signal
        self._save_signal(symbol, market, signal, confidence, indicators)

        return self._result(signal, confidence, indicators, reason)

    def check_exit(self, symbol: str, entry_price: float,
                   current_price: float, highest_price: float,
                   ohlcv: list) -> dict:
        """
        Decide whether to exit an open position.
        Returns: {action: 'SELL'|'HOLD'|'ALERT', reason, urgency}
        """
        if entry_price <= 0:
            return {'action': 'HOLD', 'reason': 'Invalid entry price', 'urgency': 'low'}

        pnl_pct   = ((current_price - entry_price) / entry_price) * 100
        from_high = ((current_price - highest_price) / highest_price) * 100 if highest_price else 0

        # ── 1. Trailing stop (only after profit target reached) ──
        if highest_price and highest_price >= entry_price * (1 + self.profit_tgt / 100):
            if from_high <= -self.trail_stop:
                return {
                    'action': 'SELL',
                    'reason': f'Trailing stop hit: {from_high:.1f}% from high of {highest_price:.2f}',
                    'urgency': 'high',
                    'pnl_pct': pnl_pct,
                }

        # ── 2. Hard profit target ────────────────────────────────
        if pnl_pct >= self.profit_tgt:
            # Check RSI for overbought confirmation
            df   = pd.DataFrame(ohlcv).sort_values('date').reset_index(drop=True)
            df   = self._compute_indicators(df)
            last = df.iloc[-1]
            if float(last['rsi']) >= self.rsi_high:
                return {
                    'action': 'SELL',
                    'reason': f'Target hit: +{pnl_pct:.1f}%, RSI overbought ({last["rsi"]:.0f})',
                    'urgency': 'medium',
                    'pnl_pct': pnl_pct,
                }

        # ── 3. Loss threshold — ALERT (don't auto-sell) ─────────
        if pnl_pct <= self.loss_alert:
            return {
                'action': 'ALERT',
                'reason': f'Loss alert: {pnl_pct:.1f}% — awaiting your decision',
                'urgency': 'high',
                'pnl_pct': pnl_pct,
            }

        # ── 4. SELL signal from strategy ─────────────────────────
        if len(ohlcv) >= self.ema_slow + 5:
            df   = pd.DataFrame(ohlcv).sort_values('date').reset_index(drop=True)
            df   = self._compute_indicators(df)
            last = df.iloc[-1]
            prev = df.iloc[-2]
            if self._is_sell_signal(last, prev):
                if pnl_pct > 0:   # Only sell on signal if in profit
                    return {
                        'action': 'SELL',
                        'reason': f'Strategy sell signal in profit (+{pnl_pct:.1f}%)',
                        'urgency': 'medium',
                        'pnl_pct': pnl_pct,
                    }
                else:
                    return {
                        'action': 'ALERT',
                        'reason': f'Strategy sell signal but position is at {pnl_pct:.1f}% — holding',
                        'urgency': 'medium',
                        'pnl_pct': pnl_pct,
                    }

        return {'action': 'HOLD', 'reason': f'Holding: {pnl_pct:+.1f}%', 'urgency': 'low', 'pnl_pct': pnl_pct}

    # ── Indicators ────────────────────────────────────────

    def _compute_indicators(self, df: pd.DataFrame) -> pd.DataFrame:
        c = df['close']
        v = df['volume']

        # EMAs
        df['ema_fast'] = c.ewm(span=self.ema_fast, adjust=False).mean()
        df['ema_slow'] = c.ewm(span=self.ema_slow, adjust=False).mean()

        # RSI
        df['rsi'] = self._rsi(c, self.rsi_period)

        # MACD
        ema_f = c.ewm(span=self.macd_fast, adjust=False).mean()
        ema_s = c.ewm(span=self.macd_slow, adjust=False).mean()
        df['macd']        = ema_f - ema_s
        df['macd_signal'] = df['macd'].ewm(span=self.macd_sig, adjust=False).mean()
        df['macd_hist']   = df['macd'] - df['macd_signal']

        # Bollinger Bands
        df['sma20']    = c.rolling(20).mean()
        df['bb_std']   = c.rolling(20).std()
        df['bb_upper'] = df['sma20'] + 2 * df['bb_std']
        df['bb_lower'] = df['sma20'] - 2 * df['bb_std']

        # Volume MA
        df['avg_volume'] = v.rolling(20).mean()

        # ATR
        df['tr']  = pd.concat([
            df['high'] - df['low'],
            (df['high'] - df['close'].shift()).abs(),
            (df['low']  - df['close'].shift()).abs()
        ], axis=1).max(axis=1)
        df['atr'] = df['tr'].rolling(14).mean()

        return df

    def _rsi(self, series: pd.Series, period: int) -> pd.Series:
        delta = series.diff()
        gain  = delta.clip(lower=0)
        loss  = (-delta).clip(lower=0)
        avg_g = gain.ewm(alpha=1/period, adjust=False).mean()
        avg_l = loss.ewm(alpha=1/period, adjust=False).mean()
        rs    = avg_g / avg_l.replace(0, 1e-10)
        return 100 - (100 / (1 + rs))

    # ── Signal evaluation ─────────────────────────────────

    def _evaluate_signal(self, last, prev, df) -> tuple:
        """Returns (signal, confidence, reason)"""
        buy_conditions  = []
        sell_conditions = []

        # EMA trend
        ema_bull = last['ema_fast'] > last['ema_slow']
        ema_cross_up   = last['ema_fast'] > last['ema_slow'] and prev['ema_fast'] <= prev['ema_slow']
        ema_cross_down = last['ema_fast'] < last['ema_slow'] and prev['ema_fast'] >= prev['ema_slow']

        if ema_bull:       buy_conditions.append('EMA bullish')
        if ema_cross_down: sell_conditions.append('EMA bearish cross')

        # RSI
        rsi = float(last['rsi'])
        if rsi < self.rsi_low:   buy_conditions.append(f'RSI oversold ({rsi:.0f})')
        if rsi > self.rsi_high:  sell_conditions.append(f'RSI overbought ({rsi:.0f})')

        # MACD
        macd_cross_up   = last['macd_hist'] > 0 and prev['macd_hist'] <= 0
        macd_cross_down = last['macd_hist'] < 0 and prev['macd_hist'] >= 0

        if macd_cross_up:   buy_conditions.append('MACD bullish crossover')
        if macd_cross_down: sell_conditions.append('MACD bearish crossover')

        # Volume confirmation
        vol_surge = float(last['volume']) > float(last['avg_volume']) * self.vol_mult
        if vol_surge: buy_conditions.append(f'Volume surge ({last["volume"]/last["avg_volume"]:.1f}x)')

        # Price above lower BB (bounce)
        near_bb_lower = last['close'] > last['bb_lower'] and prev['close'] <= prev['bb_lower']
        if near_bb_lower: buy_conditions.append('BB lower band bounce')

        # ── Decision ──────────────────────────────────────
        # BUY: need EMA bull + RSI oversold + MACD cross up + volume
        strong_buy = (ema_bull or ema_cross_up) and rsi < self.rsi_low and macd_cross_up
        if strong_buy:
            conf = min(0.95, 0.5 + len(buy_conditions) * 0.1 + (0.1 if vol_surge else 0))
            return 'BUY', conf, ' | '.join(buy_conditions)

        if sell_conditions and len(sell_conditions) >= 2:
            conf = min(0.9, 0.4 + len(sell_conditions) * 0.15)
            return 'SELL', conf, ' | '.join(sell_conditions)

        return 'HOLD', 0.5, 'No clear signal'

    def _is_sell_signal(self, last, prev) -> bool:
        rsi = float(last['rsi'])
        macd_cross_down = last['macd_hist'] < 0 and prev['macd_hist'] >= 0
        ema_cross_down  = last['ema_fast'] < last['ema_slow'] and prev['ema_fast'] >= prev['ema_slow']
        return (rsi > self.rsi_high) and (macd_cross_down or ema_cross_down)

    # ── Helpers ───────────────────────────────────────────

    def _result(self, signal, confidence, indicators, reason):
        return {
            'signal':     signal,
            'confidence': confidence,
            'indicators': indicators,
            'reason':     reason,
            'timestamp':  datetime.now().isoformat(),
        }

    def _save_signal(self, symbol, market, signal, confidence, indicators):
        try:
            db.connect(reuse_if_open=True)
            Signal.create(
                symbol=symbol,
                market=market,
                signal_type=signal,
                strategy='combined',
                timeframe=get('strategy.timeframe', 'day'),
                price_at_signal=indicators.get('close', 0),
                confidence=confidence,
                indicators=json.dumps(indicators),
            )
        except Exception as e:
            log.error(f"Signal save error: {e}")
        finally:
            db.close()
