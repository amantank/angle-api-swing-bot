"""core/logger.py — colored rotating log"""
import logging
import os
from logging.handlers import RotatingFileHandler
from core.config import get

def setup_logger(name='swingbot'):
    logger = logging.getLogger(name)
    if logger.handlers:
        return logger

    level = getattr(logging, get('logging.level', 'INFO'))
    logger.setLevel(level)

    fmt = logging.Formatter(
        '%(asctime)s | %(levelname)-8s | %(name)s | %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    )

    # Console
    ch = logging.StreamHandler()
    ch.setFormatter(fmt)
    logger.addHandler(ch)

    # File
    log_path = get('logging.file', 'logs/bot.log')
    os.makedirs(os.path.dirname(log_path), exist_ok=True)
    fh = RotatingFileHandler(
        log_path,
        maxBytes=get('logging.max_mb', 10) * 1024 * 1024,
        backupCount=get('logging.backups', 5)
    )
    fh.setFormatter(fmt)
    logger.addHandler(fh)
    return logger

log = setup_logger()
