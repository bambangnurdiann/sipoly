"""
Polymarket BTC Sniper Bot
Strategi: Masuk di 30 detik terakhir berdasarkan jarak BTC vs beat price
"""

import time
import logging
from datetime import datetime
from config import Config
from polymarket_client import PolymarketClient
from market_finder import MarketFinder
from sniper_strategy import SniperStrategy
from logger import setup_logger

def main():
    logger = setup_logger("bot")
    logger.info("=" * 60)
    logger.info("  POLYMARKET BTC SNIPER BOT DIMULAI")
    logger.info("=" * 60)

    # Init config
    cfg = Config()
    cfg.validate()

    # Init client
    client = PolymarketClient(
        private_key=cfg.PRIVATE_KEY,
        api_key=cfg.API_KEY,
        api_secret=cfg.API_SECRET,
        api_passphrase=cfg.API_PASSPHRASE,
        funder=cfg.FUNDER_ADDRESS,
        signature_type=cfg.SIGNATURE_TYPE,
    )
    logger.info("Client Polymarket berhasil diinisialisasi.")

    # Init market finder
    finder = MarketFinder(client)

    # Init strategi
    strategy = SniperStrategy(
        client=client,
        bet_amount=cfg.BET_AMOUNT,
        beat_distance=cfg.BEAT_DISTANCE,
        time_entry_max=cfg.TIME_ENTRY_MAX,
        time_entry_min=cfg.TIME_ENTRY_MIN,
        dry_run=cfg.DRY_RUN,
    )

    logger.info(f"Mode: {'DRY RUN (simulasi)' if cfg.DRY_RUN else 'LIVE TRADING'}")
    logger.info(f"Bet Amount : ${cfg.BET_AMOUNT}")
    logger.info(f"Beat Distance: ${cfg.BEAT_DISTANCE}")
    logger.info(f"Entry Window : {cfg.TIME_ENTRY_MIN}s - {cfg.TIME_ENTRY_MAX}s sebelum close")

    consecutive_errors = 0
    MAX_CONSECUTIVE_ERRORS = 10

    while True:
        try:
            # Cari market BTC aktif
            logger.info("\n[SCAN] Mencari market BTC aktif di Polymarket...")
            market = finder.find_btc_window_market()

            if not market:
                logger.warning("[SCAN] Tidak ada market BTC ditemukan. Coba lagi dalam 30 detik...")
                time.sleep(30)
                continue

            logger.info(f"[MARKET] Ditemukan: {market['question']}")
            logger.info(f"  Token UP  : {market['token_up']}")
            logger.info(f"  Token DOWN: {market['token_down']}")

            # Jalankan sniper untuk window ini
            strategy.run_window(market)
            consecutive_errors = 0

        except KeyboardInterrupt:
            logger.info("\n[STOP] Bot dihentikan oleh user.")
            break
        except Exception as e:
            consecutive_errors += 1
            logger.error(f"[ERROR] Loop utama error #{consecutive_errors}: {e}", exc_info=True)
            if consecutive_errors >= MAX_CONSECUTIVE_ERRORS:
                logger.critical("[CRITICAL] Terlalu banyak error berturut-turut. Bot berhenti.")
                break
            time.sleep(10)

    logger.info("Bot selesai.")


if __name__ == "__main__":
    main()
