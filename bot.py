"""
Polymarket BTC Sniper Bot
Strategi: Masuk di 30 detik terakhir berdasarkan jarak BTC vs beat price

FIX:
- Setelah run_window selesai, bot menunggu sampai window berganti
  (tidak langsung scan ulang dan dapat market yang sama dengan sisa < 7s)
"""

import time
import logging
from datetime import datetime
from config import Config
from polymarket_client import PolymarketClient
from market_finder import MarketFinder, WINDOW_SECONDS
from sniper_strategy import SniperStrategy
from beat_price_tracker import BeatPriceTracker
from logger import setup_logger

def main():
    logger = setup_logger("bot")
    logger.info("=" * 60)
    logger.info("  POLYMARKET BTC SNIPER BOT DIMULAI")
    logger.info("=" * 60)

    # Init config
    cfg = Config()
    cfg.validate()

    # ─── MULAI BEAT PRICE TRACKER (WebSocket RTDS) ───────────────────
    logger.info("Memulai BeatPriceTracker (RTDS WebSocket)...")
    tracker = BeatPriceTracker()
    tracker.start()

    # Tunggu koneksi pertama
    logger.info("Menunggu koneksi WebSocket dan harga Chainlink pertama...")
    for i in range(15):
        time.sleep(1)
        if tracker.get_current_price():
            logger.info(f"  ✓ Chainlink BTC/USD: ${tracker.get_current_price():,.2f}")
            break
    else:
        logger.warning("  ⚠ WebSocket belum dapat harga dalam 15s, lanjut saja...")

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

    # Init strategi (inject tracker)
    strategy = SniperStrategy(
        client=client,
        bet_amount=cfg.BET_AMOUNT,
        beat_distance=cfg.BEAT_DISTANCE,
        time_entry_max=cfg.TIME_ENTRY_MAX,
        time_entry_min=cfg.TIME_ENTRY_MIN,
        dry_run=cfg.DRY_RUN,
        tracker=tracker,
    )

    logger.info(f"Mode: {'DRY RUN (simulasi)' if cfg.DRY_RUN else 'LIVE TRADING'}")
    logger.info(f"Bet Amount   : ${cfg.BET_AMOUNT}")
    logger.info(f"Beat Distance: ${cfg.BEAT_DISTANCE}")
    logger.info(f"Entry Window : {cfg.TIME_ENTRY_MIN}s - {cfg.TIME_ENTRY_MAX}s sebelum close")

    consecutive_errors = 0
    MAX_CONSECUTIVE_ERRORS = 10

    while True:
        try:
            logger.info("\n[SCAN] Mencari market BTC aktif di Polymarket...")
            market = finder.find_btc_window_market()

            if not market:
                logger.warning("[SCAN] Tidak ada market BTC ditemukan. Coba lagi dalam 30 detik...")
                time.sleep(30)
                continue

            end_time = market.get("end_time", 0)
            remaining = end_time - time.time()

            # Ambil beat_price dari tracker untuk ditampilkan di log
            window_start_ts = market.get("window_start_ts")
            beat_display = None
            if window_start_ts:
                beat_display = tracker.get_beat_price(window_start_ts)

            logger.info(f"[MARKET] Ditemukan: {market['question']}")
            logger.info(f"  Token UP  : {market['token_up']}")
            logger.info(f"  Token DOWN: {market['token_down']}")
            logger.info(f"  Beat Price: {'$' + f'{beat_display:,.2f}' if beat_display else 'akan diambil dari RTDS WebSocket'}")
            logger.info(f"  End Time  : {end_time} (sisa {remaining:.1f}s)")
            logger.info(f"  Tracker   : connected={tracker.is_connected()}, current=${tracker.get_current_price() or 'N/A'}")

            if remaining <= 0:
                logger.warning(f"[SCAN] Window sudah expired ({remaining:.1f}s). Scan ulang...")
                time.sleep(2)
                continue

            # FIX: Jangan masuk run_window kalau sisa waktu sudah < time_entry_min
            # Ini mencegah loop liar: bot menemukan market expired, call run_window,
            # run_window langsung exit karena remaining < 7s, lalu scan ulang & repeat.
            TIME_ENTRY_MIN = cfg.TIME_ENTRY_MIN
            if remaining < TIME_ENTRY_MIN:
                logger.warning(f"[SCAN] Sisa {remaining:.1f}s < {TIME_ENTRY_MIN}s (entry_min), terlalu mepet. Tunggu window berikutnya...")
                wait = abs(remaining) + 2
                time.sleep(wait)
                continue

            if remaining >= WINDOW_SECONDS:
                wait = remaining - WINDOW_SECONDS + 5
                logger.info(f"[SCAN] Window berikutnya dalam {remaining:.0f}s. Tunggu {wait:.0f}s lalu scan ulang...")
                time.sleep(max(wait, 5))
                continue

            logger.info(f"[WINDOW] Memanggil run_window untuk {market['slug']}...")
            strategy.run_window(market)
            logger.info(f"[WINDOW] run_window selesai.")
            consecutive_errors = 0

            # ─── FIX: Tunggu sampai window ini benar-benar berganti ───
            # Tanpa ini, loop langsung scan ulang dan menemukan market
            # yang sama dengan sisa < 7s, sehingga run_window langsung
            # exit karena terlalu mepet — bot tidak pernah bet.
            now = time.time()
            wait_for_next = end_time - now + 2  # +2 detik buffer
            if wait_for_next > 0:
                logger.info(f"[SCAN] Menunggu {wait_for_next:.1f}s hingga window berganti...")
                time.sleep(wait_for_next)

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

    tracker.stop()
    logger.info("Bot selesai.")


if __name__ == "__main__":
    main()
