"""
Logger Setup
Konfigurasi logging ke console dan file secara bersamaan.
"""

import logging
import os
from logging.handlers import RotatingFileHandler
from datetime import datetime


def setup_logger(name: str = "bot", log_file: str = "logs/bot.log", level: str = "INFO") -> logging.Logger:
    """
    Setup logger dengan output ke console dan file (rotating).

    FIX: Sebelumnya hanya setup named logger "bot", sehingga semua log INFO
    dari sniper_strategy, beat_price_tracker, market_finder, dll. ditelan
    diam-diam karena root logger defaultnya WARNING.

    Sekarang: root logger juga di-setup dengan handler yang sama,
    sehingga SEMUA sub-logger otomatis terlihat di console dan file.
    """
    os.makedirs(os.path.dirname(log_file), exist_ok=True)

    log_level = getattr(logging, level.upper(), logging.INFO)

    fmt = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
    date_fmt = "%Y-%m-%d %H:%M:%S"
    formatter = logging.Formatter(fmt, datefmt=date_fmt)

    # ── Setup ROOT logger (tangkap semua sub-logger) ──────────────────
    root = logging.getLogger()
    root.setLevel(log_level)
    if not root.handlers:
        # Console handler
        ch = logging.StreamHandler()
        ch.setFormatter(formatter)
        root.addHandler(ch)

        # File handler (max 5MB, simpan 3 backup)
        fh = RotatingFileHandler(log_file, maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8")
        fh.setFormatter(formatter)
        root.addHandler(fh)

    # ── Setup named logger (untuk backward-compat) ────────────────────
    logger = logging.getLogger(name)
    logger.setLevel(log_level)

    # Submodule bot yang ingin kita lihat — pastikan level-nya benar
    for mod in ("sniper_strategy", "beat_price_tracker", "market_finder",
                "polymarket_client", "chainlink_price", "btc_price"):
        logging.getLogger(mod).setLevel(log_level)

    # Redam library eksternal yang terlalu bising
    for noisy in ("urllib3", "requests", "web3", "websocket"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    return logger
