"""
core/scheduler.py — Market-aware job scheduler

India times: IST (UTC+5:30)
US times:    EST (UTC-5) / EDT (UTC-4)
"""

import time
import pytz
import schedule
import threading
from datetime import datetime
from core.config import get
from core.logger import log


IST = pytz.timezone('Asia/Kolkata')
EST = pytz.timezone('America/New_York')


def now_ist():
    return datetime.now(IST)

def now_est():
    return datetime.now(EST)

def is_weekday(dt=None):
    dt = dt or datetime.now()
    return dt.weekday() < 5  # Mon-Fri


class Scheduler:
    def __init__(self, engine):
        self.engine = engine
        self._running = False
        self._thread  = None

    def start(self):
        self._running = True
        self._setup_jobs()
        log.info("Scheduler started")
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()

    def stop(self):
        self._running = False
        schedule.clear()
        log.info("Scheduler stopped")

    def _run_loop(self):
        while self._running:
            schedule.run_pending()
            time.sleep(30)

    def _setup_jobs(self):
        india_scan = get('scheduler.india_scan_time', '09:20')
        india_exit = get('scheduler.india_exit_check', '15:00')
        us_scan    = get('scheduler.us_scan_time', '09:45')
        us_exit    = get('scheduler.us_exit_check', '15:30')

        # India morning scan (IST)
        schedule.every().day.at(self._ist_to_local(india_scan)).do(
            self._guarded(self._india_scan)
        )
        # India exit check (IST)
        schedule.every().day.at(self._ist_to_local(india_exit)).do(
            self._guarded(self._india_exit_check)
        )
        # US morning scan (EST)
        schedule.every().day.at(self._est_to_local(us_scan)).do(
            self._guarded(self._us_scan)
        )
        # US exit check (EST)
        schedule.every().day.at(self._est_to_local(us_exit)).do(
            self._guarded(self._us_exit_check)
        )
        # Daily summary at 11 PM IST
        schedule.every().day.at(self._ist_to_local('23:00')).do(
            self._guarded(self.engine.daily_summary)
        )
        # Mid-day position check (India noon)
        schedule.every().day.at(self._ist_to_local('12:30')).do(
            self._guarded(self._india_exit_check)
        )
        # Mid-day position check (US noon EST)
        schedule.every().day.at(self._est_to_local('12:00')).do(
            self._guarded(self._us_exit_check)
        )

        log.info(f"Scheduled jobs:")
        log.info(f"  India scan:  {india_scan} IST")
        log.info(f"  India exit:  {india_exit} IST")
        log.info(f"  US scan:     {us_scan} EST")
        log.info(f"  US exit:     {us_exit} EST")

    def _guarded(self, fn):
        def wrapper():
            if not is_weekday():
                log.debug(f"Weekend — skipping {fn.__name__}")
                return
            try:
                log.info(f"Running scheduled job: {fn.__name__}")
                fn()
            except Exception as e:
                log.error(f"Scheduled job error {fn.__name__}: {e}")
                self.engine.alerter.error_alert(f"Scheduled job error: {fn.__name__}: {e}")
        return wrapper

    def _india_scan(self):
        if self.engine.zerodha and self.engine.zerodha.is_market_open():
            self.engine.run_scan('india')
        else:
            log.info("India market closed — skipping scan")

    def _india_exit_check(self):
        # Check India positions even if market is slightly outside hours
        # (allows pre-market checks)
        self.engine.run_position_check()

    def _us_scan(self):
        if self.engine.alpaca and self.engine.alpaca.is_market_open():
            self.engine.run_scan('us')
        else:
            log.info("US market closed — skipping scan")

    def _us_exit_check(self):
        self.engine.run_position_check()

    @staticmethod
    def _ist_to_local(t: str) -> str:
        """Convert IST HH:MM to local server time HH:MM for schedule"""
        h, m = map(int, t.split(':'))
        ist_dt  = IST.localize(datetime.now().replace(hour=h, minute=m, second=0))
        local_dt = ist_dt.astimezone(pytz.utc)
        return local_dt.strftime('%H:%M')

    @staticmethod
    def _est_to_local(t: str) -> str:
        """Convert EST HH:MM to local server time HH:MM"""
        h, m = map(int, t.split(':'))
        est_dt   = EST.localize(datetime.now().replace(hour=h, minute=m, second=0))
        local_dt = est_dt.astimezone(pytz.utc)
        return local_dt.strftime('%H:%M')
