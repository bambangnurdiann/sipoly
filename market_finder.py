"""
Market Finder
Mencari market BTC UP/DOWN 5-menit yang sedang aktif di Polymarket.

Strategi pencarian:
1. Hitung slug aktif berdasarkan waktu sekarang: btc-updown-5m-{timestamp}
2. Fetch event by slug via Gamma API: GET /events/slug/{slug}
3. Parse token UP/DOWN dari clobTokenIds, beat price dari groupItemThreshold
4. Fallback: list events dan filter by slug pattern
"""

import re
import json
import logging
import time
import requests
from typing import Optional, Dict
from datetime import datetime

logger = logging.getLogger("market_finder")

GAMMA_API = "https://gamma-api.polymarket.com"
SLUG_PREFIX = "btc-updown-5m"
WINDOW_SECONDS = 300  # 5 menit


class MarketFinder:
    def __init__(self, client=None):
        self.client = client

    def find_btc_window_market(self) -> Optional[Dict]:
        """
        Cari market BTC 5m yang sedang aktif.
        Coba beberapa window sekitar waktu sekarang.
        """
        now_ts = int(time.time())
        base_ts = (now_ts // WINDOW_SECONDS) * WINDOW_SECONDS

        for offset in [0, WINDOW_SECONDS, -WINDOW_SECONDS, WINDOW_SECONDS * 2]:
            target_ts = base_ts + offset
            slug = f"{SLUG_PREFIX}-{target_ts}"
            logger.info(f"  Mencoba slug: {slug}")
            market = self._fetch_event_by_slug(slug)
            if market:
                logger.info(f"  => Ditemukan: {slug}")
                return market

        # Fallback: list events
        logger.info("  Slug langsung tidak ditemukan, coba list events...")
        return self._find_via_list_events()

    def _fetch_event_by_slug(self, slug: str) -> Optional[Dict]:
        """Fetch event dari Gamma API: GET /events/slug/{slug}"""
        url = f"{GAMMA_API}/events/slug/{slug}"
        try:
            resp = requests.get(url, timeout=10)
            if resp.status_code == 404:
                return None
            resp.raise_for_status()
            event = resp.json()
            return self._parse_event(event)
        except requests.exceptions.HTTPError:
            return None
        except Exception as e:
            logger.warning(f"  Error fetch slug {slug}: {e}")
            return None

    def _find_via_list_events(self) -> Optional[Dict]:
        """Fallback: GET /events dan filter slug btc-updown-5m."""
        url = f"{GAMMA_API}/events"
        params = {"active": "true", "closed": "false", "limit": 50}
        try:
            resp = requests.get(url, params=params, timeout=10)
            resp.raise_for_status()
            events = resp.json()
            for event in events:
                slug = event.get("slug", "")
                if SLUG_PREFIX in slug:
                    parsed = self._parse_event(event)
                    if parsed:
                        logger.info(f"  => Ditemukan via list: {slug}")
                        return parsed
        except Exception as e:
            logger.warning(f"  Error list events: {e}")
        return None

    def _parse_event(self, event: Dict) -> Optional[Dict]:
        """
        Parse event Polymarket btc-updown-5m.

        Field penting dari API:
        - event.slug             : btc-updown-5m-{timestamp}
        - event.markets[]        : daftar market dalam event
        - market.clobTokenIds    : JSON string ["token_up","token_down"]
        - market.outcomes        : JSON string ["Up","Down"]
        - market.groupItemThreshold: beat price sebagai string float
        - market.endDateIso      : waktu close ISO8601
        """
        if not event:
            return None

        slug = event.get("slug", "")
        title = event.get("title", "")

        if SLUG_PREFIX not in slug:
            return None

        if event.get("closed") or not event.get("active", True):
            return None

        # End time dari slug timestamp
        end_time = self._end_time_from_slug(slug)
        if not end_time:
            end_time = self._parse_end_time(event)

        if end_time:
            remaining = end_time - time.time()
            if remaining < 0:
                logger.debug(f"  Skip {slug}: sudah tutup")
                return None
            if remaining > 600:
                logger.debug(f"  Skip {slug}: terlalu jauh ({remaining:.0f}s)")
                return None

        markets = event.get("markets", [])
        if not markets:
            return None

        token_up = None
        token_down = None
        beat_price = None
        market_id = None

        for market in markets:
            market_id = market.get("conditionId") or market.get("id")

            # Parse clobTokenIds: '["111...","222..."]'
            clob_raw = market.get("clobTokenIds", "")
            if clob_raw:
                try:
                    clob_ids = json.loads(clob_raw)
                    if len(clob_ids) >= 2:
                        token_up = str(clob_ids[0])
                        token_down = str(clob_ids[1])
                except Exception:
                    pass

            # Periksa urutan outcomes: ["Up","Down"] atau ["Down","Up"]
            outcomes_raw = market.get("outcomes", "")
            if outcomes_raw and token_up and token_down:
                try:
                    outcomes = json.loads(outcomes_raw)
                    if outcomes and outcomes[0].lower() in ("down", "no"):
                        token_up, token_down = token_down, token_up
                except Exception:
                    pass

            # Beat price dari groupItemThreshold
            threshold = market.get("groupItemThreshold")
            if threshold:
                try:
                    beat_price = float(threshold)
                except Exception:
                    pass

            if token_up and token_down:
                break

        if not token_up or not token_down:
            logger.debug(f"  Skip {slug}: tidak dapat token UP/DOWN")
            return None

        return {
            "market_id": market_id,
            "slug": slug,
            "question": title or slug,
            "token_up": token_up,
            "token_down": token_down,
            "beat_price": beat_price,
            "end_time": end_time,
        }

    def _end_time_from_slug(self, slug: str) -> Optional[float]:
        """Ekstrak timestamp dari slug btc-updown-5m-{timestamp}."""
        parts = slug.split("-")
        for part in reversed(parts):
            try:
                ts = int(part)
                if 1577836800 <= ts <= 1893456000:
                    return float(ts)
            except ValueError:
                continue
        return None

    def _parse_end_time(self, obj: Dict) -> Optional[float]:
        """Parse end time dari field event/market."""
        for field in ("endDate", "endDateIso", "end_date_iso", "closedTime"):
            val = obj.get(field)
            if val:
                try:
                    dt = datetime.fromisoformat(str(val).replace("Z", "+00:00"))
                    return dt.timestamp()
                except Exception:
                    pass
        return None

    def get_remaining_seconds(self, market: Dict) -> Optional[float]:
        end_time = market.get("end_time")
        if not end_time:
            return None
        return end_time - time.time()
