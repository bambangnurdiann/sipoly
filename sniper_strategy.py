"""
Sniper Strategy
Logika utama:
- Masuk hanya di 7-30 detik terakhir sebelum window close
- Bet UP jika BTC > beat_price + $25
- Bet DOWN jika BTC < beat_price - $25
- Skip jika jarak < $25
- 1 bet per window
"""

import time
import logging
from typing import Optional, Dict, Any

from polymarket_client import PolymarketClient
from chainlink_price import get_btc_price
from market_finder import MarketFinder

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
    ):
        self.client = client
        self.bet_amount = bet_amount
        self.beat_distance = beat_distance
        self.time_entry_max = time_entry_max
        self.time_entry_min = time_entry_min
        self.dry_run = dry_run
        self.finder = MarketFinder(client)

    def run_window(self, market: Dict):
        """
        Jalankan strategi sniper untuk satu window market.
        Loop sampai window selesai atau bet sudah dilakukan.
        """
        market_id  = market.get("market_id", "unknown")
        question   = market.get("question", "?")
        end_time   = market.get("end_time")
        beat_price = market.get("beat_price")
        token_up   = market["token_up"]
        token_down = market["token_down"]

        if not end_time:
            logger.warning(f"[WINDOW] Market {market_id} tidak punya end_time, skip.")
            return

        logger.info(f"\n[WINDOW] Masuk ke window: {question}")
        logger.info(f"  Market ID : {market_id}")
        logger.info(f"  Token UP  : {token_up[:20]}...")
        logger.info(f"  Token DOWN: {token_down[:20]}...")
        logger.info(f"  Beat Price: {f'${beat_price:,.2f}' if beat_price else 'N/A (akan pakai harga awal)'}")

        # Jika beat_price tidak ada di market data, ambil harga BTC saat window mulai
        if not beat_price:
            beat_price = self._get_beat_price_from_btc()
            logger.info(f"  Beat Price (live): ${beat_price:,.2f}")

        if not beat_price:
            logger.warning("[WINDOW] Tidak bisa dapatkan beat price. Skip window.")
            return

        bet_placed = False
        last_log_time = 0

        while True:
            now = time.time()
            remaining = end_time - now

            # Window sudah tutup
            if remaining <= 0:
                logger.info(f"[WINDOW] Window selesai. {'Bet ditempatkan.' if bet_placed else 'Tidak bet di window ini.'}")
                break

            # Sudah bet, tunggu sampai window selesai
            if bet_placed:
                time.sleep(min(remaining + 1, 5))
                continue

            # ── Zona lambat: cek setiap 2 detik ──
            if remaining > 35:
                if now - last_log_time >= 10:
                    logger.info(f"  [WAIT] Sisa {remaining:.0f}s - menunggu zona sniper (35s)...")
                    last_log_time = now
                time.sleep(2)
                continue

            # ── Zona sniper: cek setiap 200ms ──
            # Filter F1: Time Check
            if not (self.time_entry_min <= remaining <= self.time_entry_max):
                if remaining < self.time_entry_min:
                    logger.info(f"  [F1 FAIL] Sisa {remaining:.1f}s < {self.time_entry_min}s. Terlalu mepet, skip window.")
                    break
                # remaining > time_entry_max tapi <= 35: masih tunggu
                time.sleep(0.2)
                continue

            # Filter F2: Beat Distance
            btc_price = get_btc_price()
            if not btc_price:
                logger.warning("  [F2] Gagal ambil harga BTC. Coba lagi...")
                time.sleep(0.2)
                continue

            distance = btc_price - beat_price
            logger.info(
                f"  [CHECK] Sisa={remaining:.1f}s  BTC=${btc_price:,.2f}  "
                f"Beat=${beat_price:,.2f}  Jarak=${distance:+,.2f}"
            )

            if distance > self.beat_distance:
                direction = "UP"
                token_id  = token_up
            elif distance < -self.beat_distance:
                direction = "DOWN"
                token_id  = token_down
            else:
                logger.info(f"  [F2 SKIP] Jarak |${abs(distance):.2f}| < ${self.beat_distance}. Tidak bet.")
                time.sleep(0.2)
                continue

            # ── Eksekusi bet ──
            logger.info(
                f"\n  [BET] *** {'[DRY RUN] ' if self.dry_run else ''}BET {direction} ***"
                f"\n    Token    : {token_id[:30]}..."
                f"\n    Jumlah   : ${self.bet_amount}"
                f"\n    BTC      : ${btc_price:,.2f}"
                f"\n    Beat     : ${beat_price:,.2f}"
                f"\n    Jarak    : ${distance:+,.2f}"
                f"\n    Sisa     : {remaining:.1f}s"
            )

            result = self._place_bet(token_id, direction, btc_price, beat_price, remaining)
            if result:
                bet_placed = True
                logger.info(f"  [BET] Bet {direction} berhasil ditempatkan!")
                logger.info(f"  [BET] Response: {result}")

            time.sleep(0.2)

        logger.info(f"[WINDOW] Selesai. Bet placed: {bet_placed}")

    def _place_bet(
        self,
        token_id: str,
        direction: str,
        btc_price: float,
        beat_price: float,
        remaining: float,
    ) -> Optional[Dict[str, Any]]:
        """Place bet ke Polymarket (atau simulasi jika dry_run)."""
        if self.dry_run:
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
            result = self.client.place_market_order(
                token_id=token_id,
                amount_usdc=self.bet_amount,
                side="BUY",
            )
            return result
        except Exception as e:
            logger.error(f"  [BET ERROR] Gagal place order: {e}", exc_info=True)
            return None

    def _get_beat_price_from_btc(self) -> Optional[float]:
        """Ambil harga BTC saat ini sebagai beat price."""
        from chainlink_price import get_btc_price
        price = get_btc_price()
        return price
