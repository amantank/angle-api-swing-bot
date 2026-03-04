"""core/config.py — loads and validates config.yaml"""
import os
import yaml
import logging

_config = None

def load_config(path=None):
    global _config
    if _config is not None:
        return _config
    if path is None:
        path = os.path.join(os.path.dirname(__file__), '..', 'config.yaml')
    with open(path, 'r') as f:
        _config = yaml.safe_load(f)
    return _config

def get(key_path: str, default=None):
    """Dot-notation access: get('risk.capital_per_trade_inr')"""
    cfg = load_config()
    keys = key_path.split('.')
    val = cfg
    for k in keys:
        if isinstance(val, dict):
            val = val.get(k)
        else:
            return default
        if val is None:
            return default
    return val
