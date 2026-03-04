# 🤖 SwingBot — Automated Swing Trading Bot
### Zerodha (India NSE) + Alpaca (US Stocks) · Telegram Alerts · Web Dashboard

---

## ⚠️ IMPORTANT DISCLAIMER
> This bot trades with **real money**. Past performance does not guarantee future results.
> No algorithm can guarantee profit on every trade. Always test with small capital first.
> You are responsible for your own financial decisions.

---

## 🏗️ Architecture

```
swingbot/
├── main.py               ← Entry point
├── backtest.py           ← Strategy backtester
├── config.yaml           ← All your settings & API keys
├── requirements.txt
├── core/
│   ├── engine.py         ← Main orchestrator (scan → signal → order → alert)
│   ├── scheduler.py      ← Market-hour-aware job scheduler
│   ├── models.py         ← SQLite database (positions, orders, signals)
│   ├── config.py         ← Config loader
│   └── logger.py         ← Rotating log file
├── brokers/
│   ├── zerodha.py        ← Kite Connect adapter (Indian stocks)
│   └── alpaca.py         ← Alpaca Markets adapter (US stocks)
├── strategies/
│   └── swing.py          ← Combined strategy (EMA + RSI + MACD + Volume)
├── alerts/
│   └── telegram.py       ← Telegram bot alerts
├── dashboard/
│   └── app.py            ← Flask web dashboard
└── data/
    └── bot.db            ← SQLite database (auto-created)
```

---

## 🚀 Quick Setup

### 1. Install dependencies
```bash
pip install -r requirements.txt
```

### 2. Configure API keys in `config.yaml`

#### Zerodha (India)
1. Go to [kite.trade](https://kite.trade) → Create app
2. Add your `api_key` and `api_secret` to config.yaml
3. Get login URL:
   ```bash
   python main.py --login
   ```
4. Open the URL, login, copy the `request_token` from redirect URL
5. Exchange for access token:
   ```bash
   python main.py --token YOUR_REQUEST_TOKEN
   ```
6. Paste the printed access token into `config.yaml → zerodha.access_token`

#### Alpaca (US Stocks)
1. Go to [alpaca.markets](https://alpaca.markets) → Create account (free)
2. Go to Paper Trading → Generate API keys
3. Add to config.yaml
4. **Start with paper trading** (`base_url: https://paper-api.alpaca.markets`)
5. Switch to live only when you're confident

#### Telegram Bot
1. Message [@BotFather](https://t.me/BotFather) on Telegram → `/newbot`
2. Copy the bot token into config.yaml
3. Message your bot once, then get your chat_id:
   ```bash
   curl https://api.telegram.org/bot<YOUR_TOKEN>/getUpdates
   ```
4. Copy `chat.id` into config.yaml

### 3. Add stocks to watchlist in `config.yaml`
```yaml
watchlist:
  india: [RELIANCE, TCS, INFY, HDFCBANK]
  us:    [AAPL, MSFT, TSLA, NVDA]
```

### 4. Run backtest first!
```bash
# Test strategy on one stock
python backtest.py --symbol AAPL --market us --days 500

# Test entire watchlist
python backtest.py --watchlist
```

### 5. Start the bot
```bash
python main.py
```

---

## 📖 How the Strategy Works

### Buy Signal (ALL must be true)
| Condition | Value |
|-----------|-------|
| EMA 20 > EMA 50 (bullish trend) | ✓ |
| RSI < 35 (oversold — dip buy) | ✓ |
| MACD histogram crosses positive | ✓ |
| Confidence score ≥ 65% | ✓ |

### Hold Strategy (your instruction)
- Position is **held** if RSI not overbought AND no trailing stop hit
- If position goes into **loss > 5%** → Telegram alert to you, bot keeps holding
- **You decide**: reply with `/sell_SYMBOL` or `/hold_SYMBOL`

### Sell Signal (any one)
| Trigger | Action |
|---------|--------|
| Price up +15% AND RSI overbought | Auto sell |
| Trailing stop: -7% from peak (after +15%) | Auto sell |
| Strategy reversal signal AND in profit | Auto sell |
| Loss > 5% | **Alert you, hold and wait** |

---

## 🕐 Schedule

| Job | India Time | Market |
|-----|-----------|--------|
| Morning scan | 9:20 AM IST | India NSE |
| US scan | 9:45 AM EST | NYSE/NASDAQ |
| India midday check | 12:30 PM IST | India |
| US midday check | 12:00 PM EST | US |
| India exit check | 3:00 PM IST | India |
| US exit check | 3:30 PM EST | US |
| Daily summary | 11:00 PM IST | Both |

---

## 🖥️ Dashboard

Access at `http://localhost:8080` after starting the bot.

Features:
- Live open positions table
- Force-sell any position manually
- Recent signals with confidence %
- Trade history with P&L
- Trigger manual scan
- Alert log

---

## 📱 Telegram Commands (via alerts)

When you receive a loss alert, you can reply:
- `/sell_RELIANCE` — Force sell RELIANCE immediately
- `/hold_RELIANCE` — Acknowledge, keep holding

---

## ⚙️ Configuration Reference

```yaml
risk:
  capital_per_trade_inr: 20000    # Max ₹ per India trade
  capital_per_trade_usd: 300      # Max $ per US trade
  max_open_positions: 10          # Max simultaneous positions
  loss_alert_threshold_pct: -5.0  # Alert when down 5%
  profit_target_pct: 15.0         # Sell target
  trailing_stop_pct: 7.0          # Trailing stop after target
  min_holding_days: 1             # Don't sell same day as buy
```

---

## 🧪 Testing Without Real Money

1. **Alpaca**: Use paper trading URL (default in config)
2. **Zerodha**: Use `kite.trade` sandbox environment
3. **Backtest**: `python backtest.py --watchlist`
4. **Dry run**: Comment out `broker.place_market_order()` lines in `engine.py`

---

## 📋 Logs

```bash
tail -f logs/bot.log    # Follow live logs
```

---

## 🛠️ Common Issues

**Zerodha token expired daily** — Kite access tokens expire at 6 AM IST daily.
Run `python main.py --login` each morning or automate via cron + Selenium.

**Alpaca paper vs live** — Change `base_url` in config.yaml when ready for live.

**Market closed** — Bot won't place orders outside market hours (built-in check).

---

*Built with: KiteConnect · Alpaca Trade API · pandas · ta (technical-analysis) · Flask · SQLite*
