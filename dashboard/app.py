"""
dashboard/app.py — Flask web dashboard for monitoring the bot
Access at http://localhost:8080
"""

import json
from datetime import datetime
from flask import Flask, render_template_string, jsonify, request, redirect, url_for, session
from core.config import get
from core.logger import log
from core.models import Position, Order, Signal, AlertLog, db, init_db

app = Flask(__name__)
app.secret_key = get('dashboard.secret_key', 'changeme')

DASHBOARD_HTML = '''<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>SwingBot Dashboard</title>
<link href="https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;600;700&family=Syne:wght@700;800&display=swap" rel="stylesheet">
<style>
:root{--bg:#060a0e;--surf:#0d1117;--panel:#111820;--border:#1a2535;--accent:#00d4ff;--green:#00ff9d;--red:#ff4757;--yellow:#ffa500;--text:#c9d1d9;--muted:#4a5568}
*{box-sizing:border-box;margin:0;padding:0}
body{background:var(--bg);color:var(--text);font-family:'JetBrains Mono',monospace;font-size:13px}
body::before{content:'';position:fixed;inset:0;background-image:linear-gradient(rgba(0,212,255,.02)1px,transparent 1px),linear-gradient(90deg,rgba(0,212,255,.02)1px,transparent 1px);background-size:48px 48px;pointer-events:none;z-index:0}
.wrap{position:relative;z-index:1;max-width:1300px;margin:0 auto;padding:20px}
header{display:flex;align-items:center;gap:12px;border-bottom:1px solid var(--border);padding-bottom:16px;margin-bottom:24px}
.logo{width:40px;height:40px;background:linear-gradient(135deg,var(--accent),var(--green));border-radius:10px;display:flex;align-items:center;justify-content:center;font-size:20px;box-shadow:0 0 16px rgba(0,212,255,.3)}
h1{font-family:'Syne',sans-serif;font-size:20px;font-weight:800}
h1 span{color:var(--accent)}
.live-badge{margin-left:auto;font-size:10px;background:rgba(0,255,157,.1);color:var(--green);border:1px solid rgba(0,255,157,.3);padding:4px 10px;border-radius:20px;letter-spacing:1px;display:flex;align-items:center;gap:6px}
.live-dot{width:6px;height:6px;border-radius:50%;background:var(--green);animation:pulse 2s infinite}
@keyframes pulse{0%,100%{opacity:1}50%{opacity:.3}}
.grid4{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin-bottom:20px}
.card{background:var(--panel);border:1px solid var(--border);border-radius:12px;padding:16px}
.card-label{font-size:10px;text-transform:uppercase;letter-spacing:1px;color:var(--muted);margin-bottom:8px}
.card-value{font-family:'Syne',sans-serif;font-size:24px;font-weight:800}
.card-value.blue{color:var(--accent)}.card-value.green{color:var(--green)}.card-value.red{color:var(--red)}.card-value.yellow{color:var(--yellow)}
.card-sub{font-size:11px;color:var(--muted);margin-top:4px}
.section{background:var(--panel);border:1px solid var(--border);border-radius:12px;overflow:hidden;margin-bottom:16px}
.section-head{display:flex;align-items:center;justify-content:space-between;padding:12px 16px;border-bottom:1px solid var(--border)}
.section-title{font-family:'Syne',sans-serif;font-size:14px;font-weight:700}
.tab-bar{display:flex;gap:4px;padding:8px 16px;border-bottom:1px solid var(--border)}
.tab{padding:5px 14px;border-radius:6px;cursor:pointer;font-size:11px;border:1px solid transparent;transition:all .15s}
.tab.active{background:rgba(0,212,255,.1);color:var(--accent);border-color:rgba(0,212,255,.3)}
.tab:hover:not(.active){background:rgba(255,255,255,.04)}
table{width:100%;border-collapse:collapse}
thead th{background:var(--surf);padding:8px 14px;text-align:left;font-size:10px;text-transform:uppercase;letter-spacing:1px;color:var(--muted);border-bottom:1px solid var(--border)}
tbody tr{border-bottom:1px solid rgba(26,37,53,.5);transition:background .1s}
tbody tr:hover{background:rgba(0,212,255,.03)}
td{padding:10px 14px;font-size:12px}
.badge{display:inline-block;padding:2px 8px;border-radius:12px;font-size:10px;font-weight:700}
.badge-green{background:rgba(0,255,157,.1);color:var(--green)}
.badge-red{background:rgba(255,71,87,.1);color:var(--red)}
.badge-yellow{background:rgba(255,165,0,.1);color:var(--yellow)}
.badge-blue{background:rgba(0,212,255,.1);color:var(--accent)}
.pct-up{color:var(--green)}.pct-down{color:var(--red)}
.btn{padding:6px 14px;border-radius:6px;border:none;font-family:'JetBrains Mono',monospace;font-size:11px;font-weight:700;cursor:pointer;transition:all .15s}
.btn-sell{background:rgba(255,71,87,.1);color:var(--red);border:1px solid rgba(255,71,87,.3)}
.btn-sell:hover{background:rgba(255,71,87,.2)}
.btn-scan{background:linear-gradient(135deg,var(--accent),#0099cc);color:#000;padding:8px 18px;font-size:12px}
.btn-scan:hover{box-shadow:0 0 20px rgba(0,212,255,.4)}
.scroll{overflow:auto;max-height:400px}
.empty{padding:30px;text-align:center;color:var(--muted);font-size:12px}
.toolbar{display:flex;gap:8px;padding:10px 16px;border-bottom:1px solid var(--border)}
.refresh-time{margin-left:auto;font-size:10px;color:var(--muted)}
.log-feed{padding:12px 16px;max-height:160px;overflow-y:auto;font-size:11px;line-height:2;color:var(--muted)}
.log-feed .ok{color:var(--green)}.log-feed .err{color:var(--red)}.log-feed .info{color:var(--muted)}
.log-feed .ts{color:rgba(0,212,255,.4);margin-right:8px}
</style>
</head>
<body>
<div class="wrap">
  <header>
    <div class="logo">🤖</div>
    <div>
      <h1>Swing<span>Bot</span></h1>
      <div style="font-size:11px;color:var(--muted)">Zerodha + Alpaca · Combined Strategy</div>
    </div>
    <div class="live-badge"><div class="live-dot"></div>LIVE</div>
  </header>

  <!-- Stats -->
  <div class="grid4" id="statsGrid">
    <div class="card"><div class="card-label">Open Positions</div><div class="card-value blue" id="statOpen">—</div><div class="card-sub">across markets</div></div>
    <div class="card"><div class="card-label">Unrealised P&L</div><div class="card-value" id="statPnl">—</div><div class="card-sub">estimated</div></div>
    <div class="card"><div class="card-label">Signals Today</div><div class="card-value yellow" id="statSignals">—</div><div class="card-sub">buy + sell</div></div>
    <div class="card"><div class="card-label">Win Rate</div><div class="card-value green" id="statWin">—</div><div class="card-sub">closed trades</div></div>
  </div>

  <!-- Controls -->
  <div class="section" style="margin-bottom:16px">
    <div class="toolbar">
      <button class="btn btn-scan" onclick="triggerScan('both')">▶ Run Scan Now</button>
      <button class="btn" style="background:rgba(0,255,157,.1);color:var(--green);border:1px solid rgba(0,255,157,.3)" onclick="triggerPositionCheck()">⟳ Check Positions</button>
      <button class="btn" style="background:rgba(255,165,0,.1);color:var(--yellow);border:1px solid rgba(255,165,0,.3)" onclick="sendSummary()">📊 Send Summary</button>
      <div class="refresh-time" id="refreshTime">Last refresh: —</div>
    </div>
  </div>

  <!-- Positions -->
  <div class="section">
    <div class="section-head">
      <div class="section-title">Open Positions</div>
    </div>
    <div class="tab-bar">
      <div class="tab active" onclick="filterTable('all',this)">All</div>
      <div class="tab" onclick="filterTable('india',this)">🇮🇳 India</div>
      <div class="tab" onclick="filterTable('us',this)">🇺🇸 US</div>
    </div>
    <div class="scroll">
      <table>
        <thead><tr>
          <th>Symbol</th><th>Market</th><th>Qty</th><th>Entry</th>
          <th>Entry Date</th><th>Status</th><th>P&L %</th><th>Action</th>
        </tr></thead>
        <tbody id="positionsBody"><tr><td colspan="8"><div class="empty">Loading…</div></td></tr></tbody>
      </table>
    </div>
  </div>

  <!-- Recent Signals -->
  <div class="section">
    <div class="section-head"><div class="section-title">Recent Signals</div></div>
    <div class="scroll">
      <table>
        <thead><tr><th>Time</th><th>Symbol</th><th>Market</th><th>Signal</th><th>Confidence</th><th>Reason</th></tr></thead>
        <tbody id="signalsBody"><tr><td colspan="6"><div class="empty">Loading…</div></td></tr></tbody>
      </table>
    </div>
  </div>

  <!-- Closed Trades -->
  <div class="section">
    <div class="section-head"><div class="section-title">Trade History</div></div>
    <div class="scroll">
      <table>
        <thead><tr><th>Symbol</th><th>Market</th><th>Entry</th><th>Exit</th><th>P&L</th><th>P&L %</th><th>Exit Reason</th><th>Held</th></tr></thead>
        <tbody id="historyBody"><tr><td colspan="8"><div class="empty">Loading…</div></td></tr></tbody>
      </table>
    </div>
  </div>

  <!-- Alert Log -->
  <div class="section">
    <div class="section-head"><div class="section-title">Alert Log</div></div>
    <div class="log-feed" id="alertLog">Loading…</div>
  </div>
</div>

<script>
let allPositions = [];
let currentFilter = 'all';

async function api(path, method='GET', body=null) {
  const opts = { method, headers: {'Content-Type':'application/json'} };
  if (body) opts.body = JSON.stringify(body);
  const r = await fetch('/api' + path, opts);
  return r.json();
}

async function loadAll() {
  const [positions, signals, history, alerts, stats] = await Promise.all([
    api('/positions'), api('/signals'), api('/history'), api('/alerts'), api('/stats')
  ]);
  allPositions = positions.data || [];
  renderPositions(allPositions);
  renderSignals(signals.data || []);
  renderHistory(history.data || []);
  renderAlerts(alerts.data || []);
  renderStats(stats);
  document.getElementById('refreshTime').textContent = 'Last refresh: ' + new Date().toLocaleTimeString();
}

function renderStats(s) {
  if (!s) return;
  document.getElementById('statOpen').textContent = s.open_positions ?? '—';
  const pnl = s.total_pnl ?? 0;
  const el = document.getElementById('statPnl');
  el.textContent = (pnl >= 0 ? '+' : '') + pnl.toFixed(0);
  el.className = 'card-value ' + (pnl >= 0 ? 'green' : 'red');
  document.getElementById('statSignals').textContent = s.signals_today ?? '—';
  document.getElementById('statWin').textContent = s.win_rate ? s.win_rate.toFixed(0) + '%' : '—';
}

function renderPositions(positions) {
  const tbody = document.getElementById('positionsBody');
  const filtered = currentFilter === 'all' ? positions : positions.filter(p => p.market === currentFilter);
  if (!filtered.length) {
    tbody.innerHTML = '<tr><td colspan="8"><div class="empty">No open positions</div></td></tr>';
    return;
  }
  tbody.innerHTML = filtered.map(p => {
    const pctCls = p.pnl_pct >= 0 ? 'pct-up' : 'pct-down';
    const pctStr = (p.pnl_pct >= 0 ? '+' : '') + (p.pnl_pct || 0).toFixed(2) + '%';
    const flag   = p.market === 'india' ? '🇮🇳' : '🇺🇸';
    const status = p.status === 'holding_loss'
      ? '<span class="badge badge-red">⚠ Holding Loss</span>'
      : '<span class="badge badge-green">Open</span>';
    return `<tr>
      <td><strong>${p.symbol}</strong></td>
      <td>${flag} ${p.market}</td>
      <td>${p.quantity}</td>
      <td>${p.entry_price?.toFixed(2) ?? '—'}</td>
      <td>${p.entry_date ? new Date(p.entry_date).toLocaleDateString() : '—'}</td>
      <td>${status}</td>
      <td class="${pctCls}">${pctStr}</td>
      <td><button class="btn btn-sell" onclick="forceSell('${p.symbol}')">Force Sell</button></td>
    </tr>`;
  }).join('');
}

function renderSignals(signals) {
  const tbody = document.getElementById('signalsBody');
  if (!signals.length) { tbody.innerHTML = '<tr><td colspan="6"><div class="empty">No signals yet</div></td></tr>'; return; }
  tbody.innerHTML = signals.slice(0,30).map(s => {
    const badge = s.signal_type === 'BUY'
      ? '<span class="badge badge-green">BUY</span>'
      : s.signal_type === 'SELL'
      ? '<span class="badge badge-red">SELL</span>'
      : '<span class="badge badge-blue">HOLD</span>';
    const conf = ((s.confidence || 0) * 100).toFixed(0) + '%';
    return `<tr>
      <td>${new Date(s.created_at).toLocaleString()}</td>
      <td>${s.symbol}</td>
      <td>${s.market}</td>
      <td>${badge}</td>
      <td>${conf}</td>
      <td style="color:var(--muted);max-width:300px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${s.indicators || ''}</td>
    </tr>`;
  }).join('');
}

function renderHistory(history) {
  const tbody = document.getElementById('historyBody');
  if (!history.length) { tbody.innerHTML = '<tr><td colspan="8"><div class="empty">No closed trades yet</div></td></tr>'; return; }
  tbody.innerHTML = history.slice(0,50).map(p => {
    const pnl    = p.realized_pnl ?? 0;
    const pnlPct = p.pnl_pct ?? 0;
    const days   = p.held_days ?? 0;
    const pnlCls = pnl >= 0 ? 'pct-up' : 'pct-down';
    const pnlStr = (pnl >= 0 ? '+' : '') + pnl.toFixed(0);
    const pctStr = (pnlPct >= 0 ? '+' : '') + pnlPct.toFixed(1) + '%';
    return `<tr>
      <td>${p.symbol}</td>
      <td>${p.market === 'india' ? '🇮🇳' : '🇺🇸'}</td>
      <td>${p.entry_price?.toFixed(2)}</td>
      <td>${p.exit_price?.toFixed(2) ?? '—'}</td>
      <td class="${pnlCls}">${pnlStr}</td>
      <td class="${pnlCls}">${pctStr}</td>
      <td style="color:var(--muted)">${p.exit_reason || '—'}</td>
      <td>${days}d</td>
    </tr>`;
  }).join('');
}

function renderAlerts(alerts) {
  const box = document.getElementById('alertLog');
  if (!alerts.length) { box.innerHTML = '<span style="color:var(--muted)">No alerts yet</span>'; return; }
  box.innerHTML = alerts.slice(0,30).map(a => {
    const cls = a.alert_type.includes('loss') ? 'err' : a.alert_type === 'buy' ? 'ok' : 'info';
    return `<div><span class="ts">[${new Date(a.created_at).toLocaleTimeString()}]</span><span class="${cls}">${a.alert_type.toUpperCase()} ${a.symbol ? '· '+a.symbol : ''}</span></div>`;
  }).join('');
  box.scrollTop = box.scrollHeight;
}

function filterTable(filter, el) {
  currentFilter = filter;
  document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
  el.classList.add('active');
  renderPositions(allPositions);
}

async function triggerScan(market) {
  const btn = event.target;
  btn.disabled = true; btn.textContent = '⏳ Scanning…';
  try {
    const r = await api('/scan', 'POST', { market });
    alert(r.message || 'Scan started');
  } catch(e) { alert('Error: ' + e.message); }
  btn.disabled = false; btn.textContent = '▶ Run Scan Now';
  setTimeout(loadAll, 3000);
}

async function triggerPositionCheck() {
  const r = await api('/check_positions', 'POST');
  alert(r.message || 'Position check started');
  setTimeout(loadAll, 2000);
}

async function sendSummary() {
  const r = await api('/send_summary', 'POST');
  alert(r.message || 'Summary sent to Telegram');
}

async function forceSell(symbol) {
  if (!confirm(`Force sell ${symbol}? This will place a market order immediately.`)) return;
  const r = await api('/force_sell', 'POST', { symbol });
  alert(r.message || 'Sell order placed');
  setTimeout(loadAll, 2000);
}

// Auto-refresh
loadAll();
setInterval(loadAll, 30000);
</script>
</body>
</html>'''


# ── API routes ────────────────────────────────────────────────

_engine = None

def set_engine(engine):
    global _engine
    _engine = engine


@app.route('/')
def index():
    return render_template_string(DASHBOARD_HTML)


@app.route('/api/positions')
def api_positions():
    db.connect(reuse_if_open=True)
    positions = list(Position.select().where(
        Position.status.in_(['open', 'holding_loss'])
    ).order_by(Position.entry_date.desc()))
    db.close()
    return jsonify({'data': [
        {
            'id':          p.id,
            'symbol':      p.symbol,
            'market':      p.market,
            'exchange':    p.exchange,
            'quantity':    p.quantity,
            'entry_price': p.entry_price,
            'entry_date':  p.entry_date.isoformat() if p.entry_date else None,
            'status':      p.status,
            'pnl_pct':     0,  # Filled by frontend with live prices
            'alerted':     p.alerted,
        } for p in positions
    ]})


@app.route('/api/signals')
def api_signals():
    db.connect(reuse_if_open=True)
    signals = list(Signal.select().order_by(Signal.created_at.desc()).limit(50))
    db.close()
    return jsonify({'data': [
        {
            'symbol':      s.symbol,
            'market':      s.market,
            'signal_type': s.signal_type,
            'confidence':  s.confidence,
            'indicators':  s.indicators,
            'created_at':  s.created_at.isoformat(),
        } for s in signals
    ]})


@app.route('/api/history')
def api_history():
    db.connect(reuse_if_open=True)
    closed = list(Position.select().where(
        Position.status == 'closed'
    ).order_by(Position.exit_date.desc()).limit(100))
    db.close()

    result = []
    for p in closed:
        pnl     = (p.exit_price - p.entry_price) * p.quantity if p.exit_price else 0
        pnl_pct = ((p.exit_price - p.entry_price) / p.entry_price * 100) if p.exit_price else 0
        held    = (p.exit_date - p.entry_date).days if p.exit_date else 0
        result.append({
            'symbol':       p.symbol,
            'market':       p.market,
            'entry_price':  p.entry_price,
            'exit_price':   p.exit_price,
            'realized_pnl': pnl,
            'pnl_pct':      pnl_pct,
            'exit_reason':  p.exit_reason,
            'held_days':    held,
        })
    return jsonify({'data': result})


@app.route('/api/alerts')
def api_alerts():
    db.connect(reuse_if_open=True)
    alerts = list(AlertLog.select().order_by(AlertLog.created_at.desc()).limit(50))
    db.close()
    return jsonify({'data': [
        {
            'alert_type': a.alert_type,
            'symbol':     a.symbol,
            'created_at': a.created_at.isoformat(),
            'sent':       a.sent,
        } for a in alerts
    ]})


@app.route('/api/stats')
def api_stats():
    db.connect(reuse_if_open=True)
    open_count   = Position.select().where(Position.status.in_(['open','holding_loss'])).count()
    closed       = list(Position.select().where(Position.status == 'closed'))
    signals_today = Signal.select().where(
        Signal.created_at >= datetime.now().replace(hour=0, minute=0, second=0)
    ).count()

    wins  = sum(1 for p in closed if p.exit_price and p.exit_price > p.entry_price)
    total = len(closed)
    win_rate = (wins / total * 100) if total > 0 else 0
    db.close()

    return jsonify({
        'open_positions': open_count,
        'total_pnl':      0,  # Would need live prices
        'signals_today':  signals_today,
        'win_rate':       win_rate,
        'closed_trades':  total,
    })


@app.route('/api/scan', methods=['POST'])
def api_scan():
    if _engine:
        import threading
        market = request.json.get('market', 'both')
        threading.Thread(target=_engine.run_scan, args=(market,), daemon=True).start()
        return jsonify({'message': f'Scan started for {market} market'})
    return jsonify({'message': 'Engine not connected'}), 400


@app.route('/api/check_positions', methods=['POST'])
def api_check_positions():
    if _engine:
        import threading
        threading.Thread(target=_engine.run_position_check, daemon=True).start()
        return jsonify({'message': 'Position check started'})
    return jsonify({'message': 'Engine not connected'}), 400


@app.route('/api/send_summary', methods=['POST'])
def api_send_summary():
    if _engine:
        import threading
        threading.Thread(target=_engine.daily_summary, daemon=True).start()
        return jsonify({'message': 'Summary sent to Telegram'})
    return jsonify({'message': 'Engine not connected'}), 400


@app.route('/api/force_sell', methods=['POST'])
def api_force_sell():
    if _engine:
        symbol = request.json.get('symbol', '')
        success = _engine.force_sell(symbol)
        if success:
            return jsonify({'message': f'Sell order placed for {symbol}'})
        return jsonify({'message': f'No open position found for {symbol}'}), 404
    return jsonify({'message': 'Engine not connected'}), 400


@app.route('/callback')
def zerodha_callback():
    """Zerodha OAuth callback"""
    request_token = request.args.get('request_token')
    if request_token and _engine and _engine.zerodha:
        try:
            token = _engine.zerodha.set_access_token(request_token)
            return f"<h2>✅ Zerodha Connected!</h2><p>Access token set. You can close this tab.</p><script>setTimeout(()=>window.close(),3000)</script>"
        except Exception as e:
            return f"<h2>❌ Error: {e}</h2>"
    return "<h2>Invalid callback</h2>", 400


def run_dashboard(engine=None, host='0.0.0.0', port=8080):
    set_engine(engine)
    init_db()
    log.info(f"Dashboard starting at http://{host}:{port}")
    app.run(host=host, port=port, debug=False, use_reloader=False)
