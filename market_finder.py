"""
Market Finder - UPDATED
Perubahan utama:
- HAPUS logika groupItemThreshold (selalu kosong untuk btc-updown-5m)
- beat_price TIDAK diambil dari Gamma API (tidak ada di sana)
- beat_price didapat dari BeatPriceTracker (WebSocket Chainlink via RTDS)
- _parse_event tidak lagi mencari beat_price sama sekali
- Caller (sniper_strategy / bot.py) harus pakai BeatPriceTracker untuk beat_price
"""

import json
import logging
import time
import requests
from typing import Optional, Dict, List
from datetime import datetime

logger = logging.getLogger("market_finder")

GAMMA_API = "https://gamma-api.polymarket.com"
SLUG_PREFIX = "btc-updown-5m"
WINDOW_SECONDS = 300


class MarketFinder:
    def __init__(self, client=None):
        self.client = client

    def find_btc_window_market(self) -> Optional[Dict]:
        """
        Cari market BTC 5m yang sedang aktif.
        Slug = btc-updown-5m-{window_start_timestamp}
        """
        now_ts = int(time.time())
        window_start = (now_ts // WINDOW_SECONDS) * WINDOW_SECONDS

        candidates = []
        for offset in [0, WINDOW_SECONDS, -WINDOW_SECONDS]:
            start_ts = window_start + offset
            slug = f"{SLUG_PREFIX}-{start_ts}"
            end_ts = start_ts + WINDOW_SECONDS
            remaining = end_ts - now_ts
            logger.info(f"  Mencoba: {slug} (end={end_ts}, sisa={remaining:.0f}s)")

            market = self._fetch_event_by_slug(slug)
            if market:
                if not market.get("end_time"):
                    market["end_time"] = float(end_ts)
                # Simpan window_start_ts agar caller bisa fetch beat_price
                market["window_start_ts"] = start_ts
                remaining = market["end_time"] - time.time()
                logger.info(f"  => Ditemukan: {slug} | sisa {remaining:.0f}s")
                candidates.append((remaining, market))

        if not candidates:
            logger.info("  Slug tidak ditemukan, fallback ke list events...")
            return self._find_via_list_events()

        for r, m in sorted(candidates, key=lambda x: x[0]):
            logger.info(f"  Kandidat: {m['slug']} | sisa={r:.0f}s")

        still_open = [(r, m) for r, m in candidates if r > 0]
        still_open.sort(key=lambda x: x[0])

        if not still_open:
            logger.warning("  Semua kandidat expired.")
            return None

        running = [(r, m) for r, m in still_open if r <= WINDOW_SECONDS]
        if running:
            chosen_r, chosen = running[0]
            logger.info(f"  ✓ Window AKTIF dipilih: {chosen['slug']} (sisa {chosen_r:.0f}s)")
            return chosen

        chosen_r, chosen = still_open[0]
        logger.info(f"  Window berikutnya: {chosen['slug']} (sisa {chosen_r:.0f}s)")
        return chosen

    def _fetch_event_by_slug(self, slug: str) -> Optional[Dict]:
        url = f"{GAMMA_API}/events/slug/{slug}"
        try:
            resp = requests.get(url, timeout=10)
            if resp.status_code == 404:
                return None
            resp.raise_for_status()
            return self._parse_event(resp.json())
        except requests.exceptions.HTTPError:
            return None
        except Exception as e:
            logger.warning(f"  Error fetch {slug}: {e}")
            return None

    def _find_via_list_events(self) -> Optional[Dict]:
        url = f"{GAMMA_API}/events"
        params = {"active": "true", "closed": "false", "limit": 100}
        try:
            resp = requests.get(url, params=params, timeout=10)
            resp.raise_for_status()
            events = resp.json()

            candidates = []
            now = time.time()
            for event in events:
                if SLUG_PREFIX not in event.get("slug", ""):
                    continue
                parsed = self._parse_event(event)
                if not parsed:
                    continue
                if not parsed.get("end_time"):
                    ts = self._ts_from_slug(parsed["slug"])
                    if ts:
                        parsed["end_time"] = float(ts + WINDOW_SECONDS)
                        parsed["window_start_ts"] = ts
                remaining = (parsed.get("end_time") or 0) - now
                if remaining > 0:
                    candidates.append((remaining, parsed))
                    logger.info(f"  List: {parsed['slug']} | sisa={remaining:.0f}s")

            if not candidates:
                return None

            candidates.sort(key=lambda x: x[0])
            running = [(r, m) for r, m in candidates if r <= WINDOW_SECONDS]
            if running:
                return running[0][1]
            return candidates[0][1]

        except Exception as e:
            logger.warning(f"  List events error: {e}")
            return None

    def _parse_event(self, event: Dict) -> Optional[Dict]:
        if not event:
            return None

        slug = event.get("slug", "")
        title = event.get("title", "")

        if SLUG_PREFIX not in slug:
            return None
        if event.get("closed"):
            return None

        # end_time
        end_time = None
        for field in ("endDate", "closedTime", "finishedTimestamp"):
            val = event.get(field)
            if val:
                try:
                    dt = datetime.fromisoformat(str(val).replace("Z", "+00:00"))
                    end_time = dt.timestamp()
                    break
                except Exception:
                    pass

        if not end_time:
            ts = self._ts_from_slug(slug)
            if ts:
                end_time = float(ts + WINDOW_SECONDS)

        markets = event.get("markets", [])
        if not markets:
            return None

        token_up = token_down = market_id = None

        for market in markets:
            market_id = market.get("conditionId") or market.get("id")

            if not end_time:
                for field in ("endDateIso", "endDate", "closedTime"):
                    val = market.get(field)
                    if val:
                        try:
                            dt = datetime.fromisoformat(str(val).replace("Z", "+00:00"))
                            end_time = dt.timestamp()
                            break
                        except Exception:
                            pass

            # Token IDs
            clob_raw = market.get("clobTokenIds", "")
            if clob_raw:
                try:
                    clob_ids = json.loads(clob_raw)
                    if len(clob_ids) >= 2:
                        token_up = str(clob_ids[0])
                        token_down = str(clob_ids[1])
                except Exception:
                    pass

            # Pastikan token_up = "Up" outcome
            outcomes_raw = market.get("outcomes", "")
            if outcomes_raw and token_up and token_down:
                try:
                    outcomes = json.loads(outcomes_raw)
                    if outcomes and outcomes[0].lower() in ("down", "no"):
                        token_up, token_down = token_down, token_up
                except Exception:
                    pass

            # CATATAN: groupItemThreshold TIDAK digunakan untuk beat_price.
            # beat_price diambil dari BeatPriceTracker (RTDS WebSocket Chainlink).

            if token_up and token_down:
                break

        if not token_up or not token_down:
            return None

        # window_start_ts dari slug
        window_start_ts = self._ts_from_slug(slug)

        return {
            "market_id": market_id,
            "slug": slug,
            "question": title or slug,
            "token_up": token_up,
            "token_down": token_down,
            "beat_price": None,          # akan diisi oleh BeatPriceTracker
            "end_time": end_time,
            "window_start_ts": window_start_ts,
        }

    def _ts_from_slug(self, slug: str) -> Optional[int]:
        for part in reversed(slug.split("-")):
            try:
                ts = int(part)
                if 1_500_000_000 <= ts <= 2_000_000_000:
                    return ts
            except ValueError:
                continue
        return None

    def get_remaining_seconds(self, market: Dict) -> Optional[float]:
        end_time = market.get("end_time")
        if not end_time:
            return None
        return end_time - time.time()
