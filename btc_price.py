"""
BTC Price Fetcher
Mengambil harga BTC real-time dari multiple sumber publik (tanpa API key).
Fallback otomatis jika satu sumber gagal.
"""

import logging
import time
import requests
from typing import Optional

logger = logging.getLogger("btc_price")

# Cache sederhana untuk hindari terlalu banyak request
_cache: dict = {"price": None, "ts": 0}
CACHE_TTL = 2  # detik


def get_btc_price(max_age: float = CACHE_TTL) -> Optional[float]:
    """
    Ambil harga BTC terkini (USD).
    Menggunakan cache TTL pendek agar tidak spam API.
    
    Urutan sumber:
    1. Binance (paling cepat & reliable)
    2. CoinGecko (backup)
    3. Kraken (backup ke-2)
    """
    now = time.time()
    if _cache["price"] and (now - _cache["ts"]) < max_age:
        return _cache["price"]

    price = (
        _from_binance()
        or _from_kraken()
        or _from_coingecko()
    )

    if price:
        _cache["price"] = price
        _cache["ts"] = now
        logger.debug(f"BTC Price: ${price:,.2f}")

    return price


def _from_binance() -> Optional[float]:
    """Ambil dari Binance public ticker API."""
    try:
        url = "https://api.binance.com/api/v3/ticker/price"
        resp = requests.get(url, params={"symbol": "BTCUSDT"}, timeout=3)
        resp.raise_for_status()
        return float(resp.json()["price"])
    except Exception as e:
        logger.debug(f"Binance gagal: {e}")
        return None


def _from_kraken() -> Optional[float]:
    """Ambil dari Kraken public ticker API."""
    try:
        url = "https://api.kraken.com/0/public/Ticker"
        resp = requests.get(url, params={"pair": "XBTUSD"}, timeout=3)
        resp.raise_for_status()
        data = resp.json()
        result = data.get("result", {})
        pair_data = result.get("XXBTZUSD") or result.get("XBTUSD")
        if pair_data:
            return float(pair_data["c"][0])  # c = last trade price
    except Exception as e:
        logger.debug(f"Kraken gagal: {e}")
    return None


def _from_coingecko() -> Optional[float]:
    """Ambil dari CoinGecko public API (rate limited, pakai sebagai last resort)."""
    try:
        url = "https://api.coingecko.com/api/v3/simple/price"
        params = {"ids": "bitcoin", "vs_currencies": "usd"}
        resp = requests.get(url, params=params, timeout=5)
        resp.raise_for_status()
        return float(resp.json()["bitcoin"]["usd"])
    except Exception as e:
        logger.debug(f"CoinGecko gagal: {e}")
    return None


if __name__ == "__main__":
    # Test langsung
    logging.basicConfig(level=logging.DEBUG)
    price = get_btc_price()
    if price:
        print(f"BTC Price: ${price:,.2f}")
    else:
        print("Gagal ambil harga BTC.")
