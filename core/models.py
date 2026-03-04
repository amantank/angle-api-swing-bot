"""
core/models.py — SQLite database models using Peewee ORM
Tracks all positions, orders, signals, and alerts
"""

import os
from datetime import datetime
from peewee import (
    SqliteDatabase, Model, CharField, FloatField,
    IntegerField, BooleanField, DateTimeField, TextField
)

DB_PATH = os.path.join(os.path.dirname(__file__), '..', 'data', 'bot.db')
db = SqliteDatabase(DB_PATH, pragmas={'journal_mode': 'wal', 'foreign_keys': 1})


class BaseModel(Model):
    class Meta:
        database = db


class Position(BaseModel):
    """Active or closed holding"""
    symbol          = CharField(max_length=20)
    market          = CharField(max_length=10)   # 'india' | 'us'
    exchange        = CharField(max_length=10, default='NSE')

    # Entry
    entry_price     = FloatField()
    quantity        = IntegerField()
    entry_date      = DateTimeField(default=datetime.now)
    entry_order_id  = CharField(default='')

    # Exit
    exit_price      = FloatField(null=True)
    exit_date       = DateTimeField(null=True)
    exit_order_id   = CharField(default='')
    exit_reason     = CharField(default='')      # 'target' | 'trailing_stop' | 'manual' | 'signal'

    # State
    status          = CharField(default='open')  # 'open' | 'closed' | 'holding_loss'
    highest_price   = FloatField(null=True)       # For trailing stop tracking
    alerted         = BooleanField(default=False) # Loss alert sent?
    notes           = TextField(default='')

    # Computed helpers
    @property
    def cost_basis(self):
        return self.entry_price * self.quantity

    @property
    def current_pnl(self, current_price=None):
        if current_price is None:
            return 0
        return (current_price - self.entry_price) * self.quantity

    @property
    def pnl_pct(self, current_price=None):
        if current_price is None or self.entry_price == 0:
            return 0
        return ((current_price - self.entry_price) / self.entry_price) * 100

    @property
    def realized_pnl(self):
        if self.status == 'closed' and self.exit_price:
            return (self.exit_price - self.entry_price) * self.quantity
        return None

    class Meta:
        table_name = 'positions'


class Order(BaseModel):
    """Log of every order sent to broker"""
    symbol          = CharField(max_length=20)
    market          = CharField(max_length=10)
    side            = CharField(max_length=5)     # 'BUY' | 'SELL'
    order_type      = CharField(max_length=10)    # 'MARKET' | 'LIMIT'
    quantity        = IntegerField()
    price           = FloatField(null=True)
    status          = CharField(default='pending') # 'pending'|'filled'|'rejected'|'cancelled'
    broker_order_id = CharField(default='')
    filled_price    = FloatField(null=True)
    filled_qty      = IntegerField(default=0)
    created_at      = DateTimeField(default=datetime.now)
    filled_at       = DateTimeField(null=True)
    error_msg       = TextField(default='')
    position        = IntegerField(null=True)     # FK to Position.id

    class Meta:
        table_name = 'orders'


class Signal(BaseModel):
    """Technical analysis signals generated"""
    symbol          = CharField(max_length=20)
    market          = CharField(max_length=10)
    signal_type     = CharField(max_length=10)   # 'BUY' | 'SELL' | 'HOLD'
    strategy        = CharField(max_length=30)
    timeframe       = CharField(max_length=10)
    price_at_signal = FloatField()
    confidence      = FloatField(default=0.0)    # 0.0 – 1.0
    indicators      = TextField(default='{}')    # JSON of indicator values
    acted_on        = BooleanField(default=False)
    created_at      = DateTimeField(default=datetime.now)

    class Meta:
        table_name = 'signals'


class AlertLog(BaseModel):
    """Every alert/notification sent"""
    alert_type      = CharField(max_length=30)   # 'loss_alert'|'buy'|'sell'|'error'
    symbol          = CharField(max_length=20, default='')
    message         = TextField()
    channel         = CharField(max_length=20)   # 'telegram'|'email'
    sent            = BooleanField(default=False)
    created_at      = DateTimeField(default=datetime.now)

    class Meta:
        table_name = 'alert_logs'


class BotState(BaseModel):
    """Key-value store for bot runtime state"""
    key             = CharField(unique=True)
    value           = TextField()
    updated_at      = DateTimeField(default=datetime.now)

    class Meta:
        table_name = 'bot_state'


def init_db():
    """Create all tables if not exist"""
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    db.connect(reuse_if_open=True)
    db.create_tables([Position, Order, Signal, AlertLog, BotState], safe=True)
    db.close()
