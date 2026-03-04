#!/usr/bin/env python3
"""
backtest.py — Backtest the swing strategy using historical data (yfinance)

Usage:
  python backtest.py --symbol RELIANCE.NS --days 365
  python backtest.py --symbol AAPL --days 500
  python backtest.py --watchlist  # Run on all watchlist stocks
"""

import argparse
import yfinance as yf
import pandas as pd
from datetime import datetime, timedelta
from strategies.swing import SwingStrategy
from core.config import get, load_config
from tabulate import tabulate

load_config()
strategy = SwingStrategy()


def yahoo_symbol(symbol: str, market: str) -> str:
    if market == 'india':
        return symbol + '.NS'
    return symbol


def fetch_data(symbol: str, days: int = 500) -> list:
    end   = datetime.now()
    start = end - timedelta(days=days + 100)
    df = yf.download(symbol, start=start, end=end, progress=False)
    if df.empty:
        return []
    df = df.reset_index()
    return [
        {
            'date':   row['Date'],
            'open':   float(row['Open']),
            'high':   float(row['High']),
            'low':    float(row['Low']),
            'close':  float(row['Close']),
            'volume': int(row['Volume']),
        }
        for _, row in df.iterrows()
    ]


def backtest(symbol: str, market: str, days: int = 365):
    yahoo_sym = yahoo_symbol(symbol, market)
    ohlcv = fetch_data(yahoo_sym, days + 100)
    if not ohlcv:
        print(f"❌ No data for {symbol}")
        return None

    # Simulate: walk forward day by day
    min_bars = 60
    trades   = []
    position = None   # {entry_price, entry_date, entry_idx, highest}

    profit_tgt = get('risk.profit_target_pct', 15)
    trail_stop = get('risk.trailing_stop_pct', 7)
    loss_alert = get('risk.loss_alert_threshold_pct', -5)

    for i in range(min_bars, len(ohlcv)):
        window = ohlcv[:i+1]
        last   = window[-1]
        price  = last['close']

        if position is None:
            # Check for buy signal
            result = strategy.analyze(symbol, market, window)
            if result['signal'] == 'BUY' and result['confidence'] >= 0.65:
                position = {
                    'entry_price': price,
                    'entry_date':  last['date'],
                    'entry_idx':   i,
                    'highest':     price,
                    'signal':      result['reason'],
                }
        else:
            # Update trailing
            if price > position['highest']:
                position['highest'] = price

            pnl_pct    = (price - position['entry_price']) / position['entry_price'] * 100
            from_high  = (price - position['highest']) / position['highest'] * 100

            # Exit conditions
            exit_reason = None

            # Trailing stop (only after target hit)
            if position['highest'] >= position['entry_price'] * (1 + profit_tgt/100):
                if from_high <= -trail_stop:
                    exit_reason = f'Trailing stop ({from_high:.1f}%)'

            # Target + RSI
            if pnl_pct >= profit_tgt:
                res = strategy.analyze(symbol, market, window)
                rsi = res['indicators'].get('rsi', 50)
                if rsi >= get('strategy.rsi.overbought', 65):
                    exit_reason = f'Target hit + RSI overbought'

            if exit_reason:
                trades.append({
                    'entry_date':  position['entry_date'],
                    'exit_date':   last['date'],
                    'entry_price': position['entry_price'],
                    'exit_price':  price,
                    'pnl_pct':     pnl_pct,
                    'held_days':   i - position['entry_idx'],
                    'exit_reason': exit_reason,
                    'signal':      position['signal'],
                })
                position = None

    # Close any open position at last price
    if position:
        last = ohlcv[-1]
        pnl_pct = (last['close'] - position['entry_price']) / position['entry_price'] * 100
        trades.append({
            'entry_date':  position['entry_date'],
            'exit_date':   last['date'],
            'entry_price': position['entry_price'],
            'exit_price':  last['close'],
            'pnl_pct':     pnl_pct,
            'held_days':   len(ohlcv) - position['entry_idx'],
            'exit_reason': 'Still open (end of backtest)',
            'signal':      position['signal'],
        })

    return trades


def print_results(symbol: str, trades: list):
    if not trades:
        print(f"\n{symbol}: No trades generated")
        return

    total_pnl   = sum(t['pnl_pct'] for t in trades)
    wins        = [t for t in trades if t['pnl_pct'] > 0]
    losses      = [t for t in trades if t['pnl_pct'] <= 0]
    avg_win     = sum(t['pnl_pct'] for t in wins)  / len(wins)  if wins else 0
    avg_loss    = sum(t['pnl_pct'] for t in losses) / len(losses) if losses else 0
    win_rate    = len(wins) / len(trades) * 100
    avg_held    = sum(t['held_days'] for t in trades) / len(trades)

    print(f"\n{'='*60}")
    print(f"  BACKTEST: {symbol}")
    print(f"{'='*60}")
    print(f"  Trades:      {len(trades)}")
    print(f"  Win rate:    {win_rate:.0f}%  ({len(wins)}W / {len(losses)}L)")
    print(f"  Total P&L:   {total_pnl:+.1f}%")
    print(f"  Avg win:     +{avg_win:.1f}%")
    print(f"  Avg loss:    {avg_loss:.1f}%")
    print(f"  Avg holding: {avg_held:.0f} days")
    print()

    rows = [
        [
            str(t['entry_date'])[:10],
            str(t['exit_date'])[:10],
            f"{t['entry_price']:.2f}",
            f"{t['exit_price']:.2f}",
            f"{t['pnl_pct']:+.1f}%",
            f"{t['held_days']}d",
            t['exit_reason'][:40],
        ]
        for t in trades
    ]
    print(tabulate(rows,
        headers=['Entry','Exit','Buy @','Sell @','P&L%','Held','Reason'],
        tablefmt='simple'))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--symbol',    type=str, default='AAPL')
    parser.add_argument('--market',    type=str, default='us', choices=['india','us'])
    parser.add_argument('--days',      type=int, default=500)
    parser.add_argument('--watchlist', action='store_true')
    args = parser.parse_args()

    if args.watchlist:
        for sym in get('watchlist.india', []):
            trades = backtest(sym, 'india', args.days)
            if trades:
                print_results(sym, trades)

        for sym in get('watchlist.us', []):
            trades = backtest(sym, 'us', args.days)
            if trades:
                print_results(sym, trades)
    else:
        trades = backtest(args.symbol, args.market, args.days)
        if trades:
            print_results(args.symbol, trades)
