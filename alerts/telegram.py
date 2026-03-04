"""
alerts/telegram.py — Telegram bot alerts with rich formatting
"""

import asyncio
import requests
from datetime import datetime
from core.config import get
from core.logger import log
from core.models import AlertLog, db


class TelegramAlerter:
    def __init__(self):
        self.token   = get('telegram.bot_token', '')
        self.chat_id = get('telegram.chat_id', '')
        self.base    = f"https://api.telegram.org/bot{self.token}"

    def _send(self, text: str, parse_mode: str = 'HTML') -> bool:
        if not self.token or not self.chat_id:
            log.warning("Telegram not configured — skipping alert")
            return False
        try:
            resp = requests.post(
                f"{self.base}/sendMessage",
                json={
                    'chat_id':    self.chat_id,
                    'text':       text,
                    'parse_mode': parse_mode,
                    'disable_web_page_preview': True,
                },
                timeout=10,
            )
            ok = resp.status_code == 200
            if not ok:
                log.error(f"Telegram error: {resp.text}")
            return ok
        except Exception as e:
            log.error(f"Telegram send error: {e}")
            return False

    def _log_alert(self, alert_type: str, symbol: str, message: str, sent: bool):
        try:
            db.connect(reuse_if_open=True)
            AlertLog.create(
                alert_type=alert_type,
                symbol=symbol,
                message=message,
                channel='telegram',
                sent=sent,
            )
        except Exception:
            pass
        finally:
            db.close()

    # ── Alert types ───────────────────────────────────────

    def buy_alert(self, symbol: str, market: str, price: float,
                  quantity: int, confidence: float, reason: str, order_id: str):
        capital = price * quantity
        flag    = '🇮🇳' if market == 'india' else '🇺🇸'
        currency = '₹' if market == 'india' else '$'
        msg = (
            f"🟢 <b>BUY ORDER PLACED</b> {flag}\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"📌 <b>Symbol:</b>  <code>{symbol}</code>\n"
            f"💰 <b>Price:</b>   {currency}{price:,.2f}\n"
            f"📦 <b>Qty:</b>     {quantity} shares\n"
            f"💵 <b>Capital:</b> {currency}{capital:,.0f}\n"
            f"📊 <b>Confidence:</b> {confidence*100:.0f}%\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"📋 <b>Signal:</b> {reason}\n"
            f"🔖 Order ID: <code>{order_id}</code>\n"
            f"🕐 {datetime.now().strftime('%d %b %Y %H:%M')}"
        )
        sent = self._send(msg)
        self._log_alert('buy', symbol, msg, sent)

    def sell_alert(self, symbol: str, market: str, price: float,
                   quantity: int, pnl: float, pnl_pct: float, reason: str, order_id: str):
        flag     = '🇮🇳' if market == 'india' else '🇺🇸'
        currency = '₹' if market == 'india' else '$'
        emoji    = '🟢' if pnl >= 0 else '🔴'
        pnl_str  = f"+{currency}{pnl:,.0f}" if pnl >= 0 else f"-{currency}{abs(pnl):,.0f}"
        msg = (
            f"{emoji} <b>SELL ORDER PLACED</b> {flag}\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"📌 <b>Symbol:</b>  <code>{symbol}</code>\n"
            f"💰 <b>Exit Price:</b> {currency}{price:,.2f}\n"
            f"📦 <b>Qty:</b>      {quantity} shares\n"
            f"📈 <b>P&L:</b>      {pnl_str} ({pnl_pct:+.1f}%)\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"📋 <b>Reason:</b> {reason}\n"
            f"🔖 Order ID: <code>{order_id}</code>\n"
            f"🕐 {datetime.now().strftime('%d %b %Y %H:%M')}"
        )
        sent = self._send(msg)
        self._log_alert('sell', symbol, msg, sent)

    def loss_alert(self, symbol: str, market: str, entry_price: float,
                   current_price: float, pnl_pct: float, quantity: int):
        flag     = '🇮🇳' if market == 'india' else '🇺🇸'
        currency = '₹' if market == 'india' else '$'
        loss_amt = abs((current_price - entry_price) * quantity)
        msg = (
            f"⚠️ <b>LOSS ALERT — ACTION NEEDED</b> {flag}\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"📌 <b>Symbol:</b>   <code>{symbol}</code>\n"
            f"🔴 <b>P&L:</b>      {pnl_pct:+.1f}%\n"
            f"💸 <b>Loss Amt:</b> {currency}{loss_amt:,.0f}\n"
            f"📉 <b>Entry:</b>    {currency}{entry_price:,.2f}\n"
            f"📉 <b>Current:</b>  {currency}{current_price:,.2f}\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"🤔 <b>Bot is HOLDING</b> — awaiting your decision.\n"
            f"Reply options:\n"
            f"  /sell_{symbol.lower()} — Force sell now\n"
            f"  /hold_{symbol.lower()} — Keep holding\n"
            f"🕐 {datetime.now().strftime('%d %b %Y %H:%M')}"
        )
        sent = self._send(msg)
        self._log_alert('loss_alert', symbol, msg, sent)

    def profit_target_alert(self, symbol: str, market: str,
                            price: float, pnl_pct: float):
        flag = '🇮🇳' if market == 'india' else '🇺🇸'
        msg = (
            f"🎯 <b>PROFIT TARGET HIT</b> {flag}\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"📌 <code>{symbol}</code> is up <b>+{pnl_pct:.1f}%</b>\n"
            f"💰 Current Price: {price:,.2f}\n"
            f"📡 Trailing stop now active ({get('risk.trailing_stop_pct')}%)\n"
            f"🕐 {datetime.now().strftime('%d %b %Y %H:%M')}"
        )
        sent = self._send(msg)
        self._log_alert('profit_target', symbol, msg, sent)

    def daily_summary(self, india_positions: list, us_positions: list,
                      total_pnl_inr: float, total_pnl_usd: float):
        def pos_line(p):
            pct = p.get('pnl_pct', 0)
            em  = '🟢' if pct >= 0 else '🔴'
            return f"  {em} <code>{p['symbol']:<10}</code> {pct:+.1f}%"

        india_lines = '\n'.join(pos_line(p) for p in india_positions) or '  (none)'
        us_lines    = '\n'.join(pos_line(p) for p in us_positions)    or '  (none)'

        msg = (
            f"📊 <b>DAILY SUMMARY</b> — {datetime.now().strftime('%d %b %Y')}\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"🇮🇳 <b>India Positions:</b>\n{india_lines}\n"
            f"Total P&L: ₹{total_pnl_inr:+,.0f}\n\n"
            f"🇺🇸 <b>US Positions:</b>\n{us_lines}\n"
            f"Total P&L: ${total_pnl_usd:+,.0f}\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"🤖 Bot is running normally"
        )
        sent = self._send(msg)
        self._log_alert('daily_summary', '', msg, sent)

    def error_alert(self, error: str):
        msg = f"🚨 <b>BOT ERROR</b>\n<code>{error[:500]}</code>\n🕐 {datetime.now().strftime('%H:%M:%S')}"
        self._send(msg)
        self._log_alert('error', '', msg, True)

    def startup_alert(self):
        msg = (
            f"🤖 <b>Swing Bot Started</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"✅ Zerodha: Connected\n"
            f"✅ Alpaca: Connected\n"
            f"📡 Monitoring {len(get('watchlist.india',[]))} Indian + "
            f"{len(get('watchlist.us',[]))} US stocks\n"
            f"🕐 {datetime.now().strftime('%d %b %Y %H:%M')}"
        )
        self._send(msg)
