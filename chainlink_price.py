"""
Chainlink BTC/USD Price Fetcher

Polymarket btc-updown-5m menggunakan Chainlink BTC/USD data stream
sebagai sumber resolusi resmi: https://data.chain.link/streams/btc-usd

Bot ini mengambil harga dari Chainlink via:
1. Chainlink Data Streams REST API (jika punya API key)
2. On-chain via polygon RPC (baca langsung dari kontrak Chainlink)
3. Fallback ke Binance/Kraken (harga spot, bisa sedikit berbeda)

PENTING: Resolusi Polymarket berdasarkan Chainlink, bukan spot price.
Untuk akurasi maksimal, gunakan sumber Chainlink.
"""

import logging
import time
import requests
from typing import Optional

logger = logging.getLogger("chainlink_price")

# Chainlink BTC/USD Aggregator di Polygon (Mainnet)
# Address: https://docs.chain.link/data-feeds/price-feeds/addresses?network=polygon
CHAINLINK_BTC_USD_POLYGON = "0xc907E116054Ad103354f2D350FD2514433D57F6f"

# Cache
_cache: dict = {"price": None, "ts": 0}
CACHE_TTL = 2  # detik


def get_btc_price(max_age: float = CACHE_TTL) -> Optional[float]:
    """
    Ambil harga BTC terkini (USD) sesuai Chainlink.

    Urutan sumber:
    1. Chainlink on-chain via Polygon RPC (paling akurat, sesuai resolusi Polymarket)
    2. Binance spot (fallback, bisa beda beberapa sen)
    3. Kraken spot (fallback ke-2)
    """
    now = time.time()
    if _cache["price"] and (now - _cache["ts"]) < max_age:
        return _cache["price"]

    price = (
        _from_chainlink_onchain()
        or _from_binance()
        or _from_kraken()
    )

    if price:
        _cache["price"] = price
        _cache["ts"] = now
        logger.debug(f"BTC Price (Chainlink): ${price:,.2f}")

    return price


def _from_chainlink_onchain() -> Optional[float]:
    """
    Baca harga BTC/USD langsung dari smart contract Chainlink di Polygon.
    Menggunakan Polygon public RPC - tidak perlu API key.

    ABI: latestRoundData() returns (roundId, answer, startedAt, updatedAt, answeredInRound)
    answer memiliki 8 desimal.
    """
    # Public Polygon RPC endpoints
    rpc_urls = [
        "https://polygon-rpc.com",
        "https://rpc.ankr.com/polygon",
        "https://polygon-mainnet.public.blastapi.io",
    ]

    # eth_call payload untuk latestRoundData()
    # selector: keccak256("latestRoundData()") = 0xfeaf968c
    payload = {
        "jsonrpc": "2.0",
        "method": "eth_call",
        "params": [
            {
                "to": CHAINLINK_BTC_USD_POLYGON,
                "data": "0xfeaf968c",
            },
            "latest",
        ],
        "id": 1,
    }

    for rpc_url in rpc_urls:
        try:
            resp = requests.post(rpc_url, json=payload, timeout=5)
            resp.raise_for_status()
            result = resp.json()

            hex_result = result.get("result", "")
            if not hex_result or hex_result == "0x":
                continue

            # Decode: 5 x uint256 = 5 x 32 bytes = 160 bytes
            # answer adalah value ke-2 (offset 32 bytes)
            raw = hex_result[2:]  # hapus "0x"
            if len(raw) < 128:
                continue

            answer_hex = raw[64:128]  # bytes 32-64
            answer_int = int(answer_hex, 16)

            # Handle negative (two's complement) - seharusnya tidak terjadi untuk BTC price
            if answer_int > (2**255):
                answer_int = answer_int - 2**256

            # Chainlink BTC/USD punya 8 desimal
            price = answer_int / 1e8

            # Validasi range
            if 1_000 <= price <= 10_000_000:
                logger.debug(f"Chainlink on-chain ({rpc_url}): ${price:,.2f}")
                return price

        except Exception as e:
            logger.debug(f"Chainlink RPC {rpc_url} gagal: {e}")
            continue

    return None


def _from_binance() -> Optional[float]:
    """Fallback: Binance spot price."""
    try:
        resp = requests.get(
            "https://api.binance.com/api/v3/ticker/price",
            params={"symbol": "BTCUSDT"},
            timeout=3,
        )
        resp.raise_for_status()
        price = float(resp.json()["price"])
        logger.debug(f"Binance fallback: ${price:,.2f}")
        return price
    except Exception as e:
        logger.debug(f"Binance gagal: {e}")
        return None


def _from_kraken() -> Optional[float]:
    """Fallback ke-2: Kraken spot price."""
    try:
        resp = requests.get(
            "https://api.kraken.com/0/public/Ticker",
            params={"pair": "XBTUSD"},
            timeout=3,
        )
        resp.raise_for_status()
        data = resp.json()
        result = data.get("result", {})
        pair_data = result.get("XXBTZUSD") or result.get("XBTUSD")
        if pair_data:
            price = float(pair_data["c"][0])
            logger.debug(f"Kraken fallback: ${price:,.2f}")
            return price
    except Exception as e:
        logger.debug(f"Kraken gagal: {e}")
    return None


if __name__ == "__main__":
    logging.basicConfig(level=logging.DEBUG)
    print("Test Chainlink BTC/USD Price...")
    print(f"  On-chain : {_from_chainlink_onchain()}")
    print(f"  Binance  : {_from_binance()}")
    print(f"  Kraken   : {_from_kraken()}")
    price = get_btc_price()
    if price:
        print(f"\n=> Final: ${price:,.2f}")
    else:
        print("\n=> GAGAL ambil harga")
