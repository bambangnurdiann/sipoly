"""
Beat Price Tracker - ACCURATE + FIXED
======================================
Fix:
1. is_connected threshold dinaikkan ke 120 detik
   (Chainlink bisa jarang update, 30 detik terlalu ketat)
2. Reconnect lebih cepat jika koneksi hilang (backoff lebih kecil)
3. Format string bug fixed
"""

import json
import logging
import threading
import time
from typing import Optional, List, Tuple

try:
    import websocket
except ImportError:
    raise ImportError("Install: pip install websocket-client")

logger = logging.getLogger("beat_price_tracker")

RTDS_URL = "wss://ws-live-data.polymarket.com"
WINDOW_SECONDS = 300

# Threshold detik tanpa pesan sebelum dianggap disconnect
# Chainlink bisa jarang update — 30 detik terlalu ketat, pakai 120 detik
CONNECTED_THRESHOLD_SEC = 120

SUBSCRIBE_CHAINLINK = json.dumps({
    "action": "subscribe",
    "subscriptions": [{
        "topic": "crypto_prices_chainlink",
        "type": "*",
        "filters": json.dumps({"symbol": "btc/usd"})
    }]
})

SUBSCRIBE_BINANCE = json.dumps({
    "action": "subscribe",
    "subscriptions": [{
        "topic": "crypto_prices",
        "type": "update"
    }]
})


class BeatPriceTracker:
    def __init__(self):
        self._lock = threading.Lock()

        # Harga terkini (terus diupdate tiap ada data baru)
        self._current_price: Optional[float] = None
        self._source: str = "none"

        # beat_price per window_ts
        # key = window_start_ts, value = price
        self._beat_prices: dict = {}
        # metadata beat per window (untuk kualitas data)
        # key = window_start_ts, value = {"source": str, "price_ts": float, "diff": float}
        self._beat_meta: dict = {}

        # Buffer snapshot: list of (price_ts_sec, price) sebelum diproses
        self._snapshot_buffer: List[Tuple[float, float]] = []

        self._last_msg_ts: float = 0
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._ws: Optional[websocket.WebSocketApp] = None
        self._use_fallback = False

    # ─── Public API ──────────────────────────────────────────────────

    def start(self):
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._run_forever, daemon=True, name="beat-ws")
        self._thread.start()
        logger.info("[BeatTracker] Started.")

    def stop(self):
        self._running = False
        if self._ws:
            try:
                self._ws.close()
            except Exception:
                pass

    def get_beat_price(self, window_ts: Optional[int] = None) -> Optional[float]:
        """
        Kembalikan beat_price untuk window_ts tertentu.
        beat_price = harga Chainlink yang timestamp-nya PALING DEKAT dengan window_ts.
        """
        if window_ts is None:
            window_ts = (int(time.time()) // WINDOW_SECONDS) * WINDOW_SECONDS

        with self._lock:
            # Cek apakah sudah ada di cache
            if window_ts in self._beat_prices:
                return self._beat_prices[window_ts]

            # Coba hitung dari snapshot buffer
            if self._snapshot_buffer:
                # Hanya gunakan snapshot jika window berada di rentang data realtime
                # (hindari "cache lama" yang jauh dari window aktif)
                first_ts = self._snapshot_buffer[0][0]
                last_ts = self._snapshot_buffer[-1][0]
                if not (first_ts - 120 <= window_ts <= last_ts + 120):
                    return None

                price = self._find_closest_price(self._snapshot_buffer, float(window_ts))
                if price:
                    self._beat_prices[window_ts] = price
                    return price

        return None

    def get_current_price(self) -> Optional[float]:
        with self._lock:
            return self._current_price

    def get_source(self) -> str:
        with self._lock:
            return self._source

    def is_connected(self) -> bool:
        """
        FIX: threshold dinaikkan ke CONNECTED_THRESHOLD_SEC (120s).
        Chainlink bisa jarang update sehingga 30 detik terlalu ketat
        dan menyebabkan bot terus menganggap tracker disconnect.
        """
        return self._running and (time.time() - self._last_msg_ts) < CONNECTED_THRESHOLD_SEC

    def wait_for_beat_price(self, window_ts: int, timeout: float = 15.0) -> Optional[float]:
        deadline = time.time() + timeout
        while time.time() < deadline:
            price = self.get_beat_price(window_ts)
            if price is not None:
                return price
            time.sleep(0.05)
        logger.warning(f"[BeatTracker] Timeout {timeout:.0f}s untuk window {window_ts}")
        return None

    # ─── Internal ────────────────────────────────────────────────────

    @staticmethod
    def _find_closest_price(buffer: List[Tuple[float, float]], target_ts: float) -> Optional[float]:
        """Cari harga dengan timestamp paling dekat ke target_ts."""
        if not buffer:
            return None
        closest = min(buffer, key=lambda x: abs(x[0] - target_ts))
        diff = abs(closest[0] - target_ts)
        logger.debug(f"[BeatTracker] closest to {target_ts}: ts={closest[0]} price={closest[1]:.2f} diff={diff:.1f}s")
        return closest[1]

    def _ms_to_sec(self, ts: float) -> float:
        """Konversi timestamp ms ke detik jika perlu."""
        if ts > 1_700_000_000_000:
            return ts / 1000.0
        return float(ts)

    def _run_forever(self):
        backoff = 1
        fail_count = 0

        while self._running:
            try:
                mode = "binance" if self._use_fallback else "chainlink"
                sub_msg = SUBSCRIBE_BINANCE if self._use_fallback else SUBSCRIBE_CHAINLINK
                logger.info(f"[BeatTracker] Connecting... mode={mode}")

                self._ws = websocket.WebSocketApp(
                    RTDS_URL,
                    on_open=lambda ws, m=sub_msg, n=mode: self._on_open(ws, m, n),
                    on_message=self._on_message,
                    on_error=self._on_error,
                    on_close=self._on_close,
                )
                self._ws.run_forever(ping_interval=10, ping_timeout=5)

                if self._running:
                    fail_count += 1
                    if fail_count >= 3 and not self._use_fallback:
                        logger.warning("[BeatTracker] Chainlink 3x gagal → switch Binance")
                        self._use_fallback = True
                        fail_count = 0

                    # FIX: backoff lebih kecil agar reconnect lebih cepat
                    backoff = min(backoff * 2, 10)
                    logger.info(f"[BeatTracker] Reconnect dalam {backoff}s...")
                    time.sleep(backoff)

            except Exception as e:
                logger.error(f"[BeatTracker] Error: {e}")
                time.sleep(3)

    def _on_open(self, ws, sub_msg: str, mode: str):
        logger.info(f"[BeatTracker] Connected! mode={mode}")
        ws.send(sub_msg)

    def _on_message(self, ws, raw: str):
        self._last_msg_ts = time.time()

        if not raw or not raw.strip():
            return

        try:
            msg = json.loads(raw)
        except json.JSONDecodeError:
            return

        topic = msg.get("topic", "")
        payload = msg.get("payload", {})

        if not isinstance(payload, dict):
            return

        # ── FORMAT 1: Snapshot (array data[]) ──
        data_array = payload.get("data")
        if data_array and isinstance(data_array, list):
            self._process_snapshot(data_array, topic)
            return

        # ── FORMAT 2: Live update ──
        value = payload.get("value")
        if value is not None:
            symbol = payload.get("symbol", "")
            if topic == "crypto_prices_chainlink" and symbol and symbol != "btc/usd":
                return
            if topic == "crypto_prices" and symbol and symbol not in ("btcusdt", ""):
                return
            raw_ts = payload.get("timestamp", 0)
            price_ts = self._ms_to_sec(raw_ts) if raw_ts else time.time()
            self._process_live(float(value), price_ts, topic)

    def _process_snapshot(self, data_array: list, topic: str):
        """
        Proses snapshot historis.
        Simpan semua entry ke buffer, lalu hitung beat_price untuk
        setiap window yang relevan.
        """
        source = "chainlink" if "chainlink" in topic else "binance"
        entries: List[Tuple[float, float]] = []

        for entry in data_array:
            try:
                price = float(entry["value"])
                raw_ts = entry.get("timestamp", 0)
                price_ts = self._ms_to_sec(raw_ts)
                if 1_000 <= price <= 10_000_000 and price_ts > 1_500_000_000:
                    entries.append((price_ts, price))
            except Exception:
                continue

        if not entries:
            logger.warning(f"[BeatTracker] Snapshot kosong dari {source}")
            return

        entries.sort(key=lambda x: x[0])
        logger.info(
            f"[BeatTracker] Snapshot {source}: {len(entries)} entries | "
            f"${entries[0][1]:,.2f} → ${entries[-1][1]:,.2f} | "
            f"span {entries[-1][0]-entries[0][0]:.0f}s"
        )

        with self._lock:
            # Update buffer (merge + dedup)
            existing_ts = {e[0] for e in self._snapshot_buffer}
            for e in entries:
                if e[0] not in existing_ts:
                    self._snapshot_buffer.append(e)
            self._snapshot_buffer.sort(key=lambda x: x[0])

            # Update current_price = entri terbaru
            if entries:
                latest_ts, latest_price = entries[-1]
                self._current_price = latest_price
                self._source = source
                logger.info(f"[BeatTracker] current_price dari snapshot: ${latest_price:,.4f}")

            # Hitung beat_price untuk window yang ada di rentang snapshot
            if self._snapshot_buffer:
                first_ts = self._snapshot_buffer[0][0]
                last_ts  = self._snapshot_buffer[-1][0]
                first_window = int(first_ts // WINDOW_SECONDS) * WINDOW_SECONDS
                last_window  = int(last_ts  // WINDOW_SECONDS) * WINDOW_SECONDS
                wts = first_window
                while wts <= last_window + WINDOW_SECONDS:
                    if wts not in self._beat_prices:
                        closest = self._find_closest_price(self._snapshot_buffer, float(wts))
                        if closest:
                            self._beat_prices[wts] = closest
                            logger.info(
                                f"[BeatTracker] beat_price[{wts}] = ${closest:,.4f} "
                                f"(source={source})"
                            )
                    wts += WINDOW_SECONDS

    def _process_live(self, price: float, price_ts: float, topic: str):
        """Proses satu live update."""
        if not (1_000 <= price <= 10_000_000):
            return

        source = "chainlink" if "chainlink" in topic else "binance"
        price_window_ts = int(price_ts // WINDOW_SECONDS) * WINDOW_SECONDS

        with self._lock:
            old = self._current_price
            self._current_price = price
            self._source = source

            # Tambah ke buffer untuk lookup akurat
            self._snapshot_buffer.append((price_ts, price))
            # Jaga buffer tidak terlalu besar (simpan 10 menit terakhir)
            cutoff = price_ts - 600
            self._snapshot_buffer = [(t, p) for t, p in self._snapshot_buffer if t >= cutoff]

            # Pilih beat paling dekat ke awal window.
            # Chainlink harus lebih diprioritaskan dari Binance.
            existing_meta = self._beat_meta.get(price_window_ts)
            diff = abs(price_ts - price_window_ts)

            should_update = False
            if existing_meta is None:
                should_update = True
            else:
                old_source = existing_meta.get("source")
                old_diff = float(existing_meta.get("diff", 1e12))

                # Jika sebelumnya Binance lalu sekarang Chainlink, override langsung
                if old_source != "chainlink" and source == "chainlink":
                    should_update = True
                # Source sama: ambil yang timestamp-nya lebih dekat ke window start
                elif old_source == source and diff < old_diff:
                    should_update = True

            if should_update:
                self._beat_prices[price_window_ts] = price
                self._beat_meta[price_window_ts] = {
                    "source": source,
                    "price_ts": price_ts,
                    "diff": diff,
                }
                logger.info(
                    f"[BeatTracker] ★ WINDOW {price_window_ts} beat=${price:,.4f} "
                    f"| src={source} | diff={diff:.3f}s"
                )
            elif old != price:
                logger.debug(f"[BeatTracker] live {source}: ${price:,.4f}")

    def get_beat_meta(self, window_ts: int) -> Optional[dict]:
        with self._lock:
            return self._beat_meta.get(window_ts)

    def _on_error(self, ws, error):
        logger.warning(f"[BeatTracker] WS error: {error}")

    def _on_close(self, ws, code, msg):
        logger.info(f"[BeatTracker] WS closed: code={code}")


# ─── Singleton ───────────────────────────────────────────────────────────────

_tracker: Optional[BeatPriceTracker] = None


def get_tracker() -> BeatPriceTracker:
    global _tracker
    if _tracker is None:
        _tracker = BeatPriceTracker()
        _tracker.start()
        time.sleep(2)
    return _tracker


# ─── Standalone test ─────────────────────────────────────────────────────────

if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
    )
    print("Test BeatPriceTracker — Ctrl+C untuk stop\n")
    print("Bandingkan 'beat' dengan 'Price To Beat' di UI Polymarket!\n")

    tracker = BeatPriceTracker()
    tracker.start()

    try:
        for i in range(600):
            time.sleep(1)
            current = tracker.get_current_price()
            source  = tracker.get_source()
            now     = int(time.time())
            wts     = (now // 300) * 300
            beat    = tracker.get_beat_price(wts)
            sisa    = wts + 300 - now

            if i % 5 == 0:
                beat_str    = f"${beat:,.4f}"    if beat    else "WAITING"
                current_str = f"${current:,.4f}" if current else "N/A"
                print(
                    f"[{i:03d}s] "
                    f"current={current_str:>18}  "
                    f"beat={beat_str:>18}  "
                    f"sisa={sisa:>3}s  "
                    f"src={source:<10}"
                )
    except KeyboardInterrupt:
        pass
    finally:
        tracker.stop()
        print("\nDone.")
