"""
Sniper Strategy - FIXED
========================
Fix:
1. wait_timeout untuk beat_price lebih generous dan tidak pernah negatif
2. Zona sniper lebih verbose — log setiap iterasi agar mudah debug
3. Fallback beat_price pakai current_price dengan peringatan jelas
"""

import time
import logging
from typing import Optional, Dict, Any

from polymarket_client import PolymarketClient
from market_finder import MarketFinder, WINDOW_SECONDS
from beat_price_tracker import BeatPriceTracker, get_tracker

logger = logging.getLogger("sniper_strategy")


class SniperStrategy:
    def __init__(
        self,
        client: PolymarketClient,
        bet_amount: float = 1.0,
        beat_distance: float = 25.0,
        time_entry_max: int = 30,
        time_entry_min: int = 7,
        dry_run: bool = True,
        tracker: Optional[BeatPriceTracker] = None,
    ):
        self.client = client
        self.bet_amount = bet_amount
        self.beat_distance = beat_distance
        self.time_entry_max = time_entry_max
        self.time_entry_min = time_entry_min
        self.dry_run = dry_run
        self.finder = MarketFinder(client)
        self.tracker: BeatPriceTracker = tracker or get_tracker()

    def _get_btc_price_with_retry(self, retries: int = 3) -> Optional[float]:
        """
        Ambil harga BTC terkini (untuk komparasi dengan beat_price).
        Urutan: tracker WebSocket → Chainlink on-chain → Binance → Kraken
        """
        # 1. Coba dari tracker WebSocket (paling cepat, sudah live)
        price = self.tracker.get_current_price()
        if price and price > 1000:
            logger.debug(f"  [BTC] Dari tracker WebSocket: ${price:,.2f}")
            return price

        # 2. Fallback ke sumber lain
        for attempt in range(1, retries + 1):
            try:
                from chainlink_price import get_btc_price
                price = get_btc_price(max_age=1)
                if price and price > 1000:
                    return price
                logger.warning(f"  [BTC] Attempt {attempt}: harga tidak valid ({price})")
            except Exception as e:
                logger.warning(f"  [BTC] Attempt {attempt} error: {e}")
            time.sleep(0.3)
        return None

    def _get_beat_price(self, window_start_ts: int, remaining_at_start: float) -> Optional[float]:
        """
        Ambil beat_price untuk window ini via BeatPriceTracker.

        FIX: timeout dihitung lebih generous.
        Jika window masih panjang, kita punya banyak waktu.
        Tapi jika window sudah mepet, langsung ambil seadanya.
        """
        # Cek langsung dulu (biasanya sudah ada dari snapshot)
        price = self.tracker.get_beat_price(window_start_ts)
        if price:
            meta = self.tracker.get_beat_meta(window_start_ts) or {}
            source = meta.get("source", "unknown")
            diff = meta.get("diff")
            if source == "chainlink":
                extra = f", diff={diff:.3f}s" if isinstance(diff, (float, int)) else ""
                logger.info(f"  [BEAT] Beat price realtime Chainlink: ${price:,.2f} (window={window_start_ts}{extra})")
                return price
            logger.warning(
                f"  [BEAT] Beat tersedia tapi source={source} (bukan chainlink). "
                f"Lanjut menunggu data chainlink realtime..."
            )

        # Belum ada — hitung timeout
        # Jika sisa waktu > time_entry_max+10: bisa tunggu agak lama
        # Jika sudah dekat waktu entry: tunggu sebentar saja
        if remaining_at_start > self.time_entry_max + 10:
            timeout = 20.0
        elif remaining_at_start > self.time_entry_max:
            timeout = 10.0
        else:
            timeout = 5.0

        logger.info(
            f"  [BEAT] Menunggu beat_price untuk window {window_start_ts} "
            f"(timeout={timeout:.0f}s, remaining={remaining_at_start:.0f}s)..."
        )
        price = self.tracker.wait_for_beat_price(window_start_ts, timeout=timeout)
        if price:
            meta = self.tracker.get_beat_meta(window_start_ts) or {}
            source = meta.get("source", "unknown")
            diff = meta.get("diff")
            if source == "chainlink":
                extra = f", diff={diff:.3f}s" if isinstance(diff, (float, int)) else ""
                logger.info(f"  [BEAT] Beat price didapat realtime Chainlink: ${price:,.2f}{extra}")
                return price
            logger.error(
                f"  [BEAT] Data beat didapat tapi source={source} (bukan chainlink), dianggap tidak valid."
            )
            return None
        else:
            logger.error(
                f"  [BEAT] TIMEOUT — beat_price tidak tersedia setelah {timeout:.0f}s.\n"
                f"         Pastikan BeatPriceTracker berjalan dan terhubung ke RTDS."
            )
        return price

    def run_window(self, market: Dict):
        """
        Jalankan strategi sniper untuk satu window market.
        """
        market_id       = market.get("market_id", "unknown")
        question        = market.get("question", "?")
        end_time        = market.get("end_time")
        token_up        = market["token_up"]
        token_down      = market["token_down"]
        window_start_ts = market.get("window_start_ts")

        if not end_time:
            logger.error(f"[WINDOW] ABORT: Market {market_id} tidak punya end_time!")
            return

        remaining_at_start = end_time - time.time()

        logger.info(f"[WINDOW] === MULAI WINDOW ===")
        logger.info(f"  Question      : {question}")
        logger.info(f"  Market ID     : {market_id}")
        logger.info(f"  Window Start  : {window_start_ts}")
        logger.info(f"  End Time      : {end_time}")
        logger.info(f"  Sisa awal     : {remaining_at_start:.1f}s")
        logger.info(f"  Tracker OK    : {self.tracker.is_connected()}")

        # === AMBIL BEAT PRICE via RTDS WebSocket ===
        beat_price = None
        if window_start_ts:
            beat_price = self._get_beat_price(window_start_ts, remaining_at_start)

        if not beat_price:
            logger.error(
                "[WINDOW] ABORT: beat_price realtime Chainlink tidak tersedia. "
                "Tidak pakai estimasi/cached fallback agar tidak meleset dari Polymarket."
            )
            return

        logger.info(f"[WINDOW] Beat Price   : ${beat_price:,.2f}")

        bet_placed = False
        last_log_time = 0
        iteration = 0
        skip_count = 0          # berapa kali F2 SKIP
        last_skip_reason = ""   # alasan skip terakhir

        while True:
            iteration += 1
            now = time.time()
            remaining = end_time - now

            if remaining <= 0:
                bet_status = "YA ✓" if bet_placed else ("TIDAK ✗ — " + (last_skip_reason or "UNKNOWN"))
                logger.info(
                    f"[WINDOW] Window SELESAI setelah {iteration} iterasi. Bet: {bet_status}"
                )
                break

            if bet_placed:
                sleep_dur = min(remaining + 1, 5)
                time.sleep(sleep_dur)
                continue

            # ── ZONA LAMBAT: > time_entry_max + 5 detik ──
            if remaining > self.time_entry_max + 5:
                if now - last_log_time >= 10:
                    logger.info(f"  [WAIT] Sisa {remaining:.0f}s → zona sniper di {self.time_entry_max}s")
                    last_log_time = now
                time.sleep(2)
                continue

            # ── ZONA TRANSISI: time_entry_max s/d time_entry_max+5 ──
            if remaining > self.time_entry_max:
                logger.info(f"  [TRANS] Sisa {remaining:.1f}s — bersiap masuk zona sniper...")
                time.sleep(0.2)
                continue

            # ── ZONA SNIPER: time_entry_min s/d time_entry_max ──

            if remaining < self.time_entry_min:
                logger.warning(
                    f"  [F1 FAIL] Sisa {remaining:.1f}s < {self.time_entry_min}s — terlalu mepet, skip!"
                )
                last_skip_reason = f"F1_TERLALU_MEPET (remaining={remaining:.1f}s)"
                break

            logger.info(f"  [F1 OK] Sisa {remaining:.1f}s — dalam zona sniper")

            # F2: Ambil harga BTC terkini
            btc_price = self._get_btc_price_with_retry(retries=2)
            if not btc_price:
                logger.error(f"  [F2 ERROR] GAGAL ambil harga BTC! Retry...")
                last_skip_reason = "F2_GAGAL_AMBIL_HARGA"
                time.sleep(0.2)
                continue

            distance = btc_price - beat_price
            logger.info(
                f"  [F2] BTC=${btc_price:,.2f}  Beat=${beat_price:,.2f}  "
                f"Jarak=${distance:+,.2f}  Threshold=±${self.beat_distance}"
            )

            if distance > self.beat_distance:
                direction = "UP"
                token_id  = token_up
                logger.info(f"  [F2 OK] BTC jauh di ATAS beat price → BET UP")
            elif distance < -self.beat_distance:
                direction = "DOWN"
                token_id  = token_down
                logger.info(f"  [F2 OK] BTC jauh di BAWAH beat price → BET DOWN")
            else:
                skip_count += 1
                last_skip_reason = f"F2_JARAK_TERLALU_DEKAT (${abs(distance):.2f} < ${self.beat_distance})"
                logger.info(
                    f"  [F2 SKIP #{skip_count}] |${abs(distance):.2f}| < ${self.beat_distance} — jarak terlalu dekat, tunggu..."
                )
                time.sleep(0.2)
                continue

            logger.info(
                f"\n  {'[DRY RUN] ' if self.dry_run else ''}[BET] *** EKSEKUSI BET {direction} ***"
                f"\n    Direction : {direction}"
                f"\n    Token     : {token_id[:40]}..."
                f"\n    Amount    : ${self.bet_amount}"
                f"\n    BTC Price : ${btc_price:,.2f}"
                f"\n    Beat Price: ${beat_price:,.2f}"
                f"\n    Distance  : ${distance:+,.2f}"
                f"\n    Remaining : {remaining:.1f}s"
            )

            result = self._place_bet(token_id, direction, btc_price, beat_price, remaining)

            if result:
                bet_placed = True
                logger.info(f"  [BET SUCCESS] Bet {direction} berhasil! ✓")
                logger.info(f"  [BET RESULT] {result}")
            else:
                logger.error(f"  [BET FAILED] Bet {direction} GAGAL!")

            time.sleep(0.2)

        logger.info(f"[WINDOW] === SELESAI === bet_placed={bet_placed}")

    def _place_bet(
        self,
        token_id: str,
        direction: str,
        btc_price: float,
        beat_price: float,
        remaining: float,
    ) -> Optional[Dict[str, Any]]:
        if self.dry_run:
            logger.info("  [DRY RUN] Order tidak dikirim ke Polymarket (simulasi).")
            return {
                "dry_run": True,
                "direction": direction,
                "token_id": token_id,
                "amount": self.bet_amount,
                "btc_price": btc_price,
                "beat_price": beat_price,
                "remaining": remaining,
                "timestamp": time.time(),
            }

        try:
            logger.info("  [ORDER] Mengirim order ke Polymarket...")
            result = self.client.place_market_order(
                token_id=token_id,
                amount_usdc=self.bet_amount,
                side="BUY",
            )
            return result
        except Exception as e:
            logger.error(f"  [ORDER ERROR] place_market_order gagal: {e}", exc_info=True)
            return None
