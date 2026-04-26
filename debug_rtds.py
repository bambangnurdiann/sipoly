"""
debug_rtds.py
Test semua format subscribe yang mungkin ke Polymarket RTDS.
Jalankan: python debug_rtds.py
"""
import websocket
import json
import time
import threading

RTDS_URL = "wss://ws-live-data.polymarket.com"

# Semua format yang akan dicoba, satu per satu
SUBSCRIBE_FORMATS = {
    "A_chainlink_json_filter": {
        "action": "subscribe",
        "subscriptions": [{
            "topic": "crypto_prices_chainlink",
            "type": "*",
            "filters": json.dumps({"symbol": "btc/usd"})
        }]
    },
    "B_chainlink_no_filter": {
        "action": "subscribe",
        "subscriptions": [{
            "topic": "crypto_prices_chainlink",
            "type": "*",
            "filters": ""
        }]
    },
    "C_chainlink_string_filter": {
        "action": "subscribe",
        "subscriptions": [{
            "topic": "crypto_prices_chainlink",
            "type": "*",
            "filters": "btc/usd"
        }]
    },
    "D_binance_btcusdt": {
        "action": "subscribe",
        "subscriptions": [{
            "topic": "crypto_prices",
            "type": "update",
            "filters": "btcusdt"
        }]
    },
    "E_binance_no_filter": {
        "action": "subscribe",
        "subscriptions": [{
            "topic": "crypto_prices",
            "type": "update"
        }]
    },
    "F_chainlink_update_type": {
        "action": "subscribe",
        "subscriptions": [{
            "topic": "crypto_prices_chainlink",
            "type": "update",
            "filters": json.dumps({"symbol": "btc/usd"})
        }]
    },
}


def test_format(name, subscribe_msg):
    print(f"\n{'='*60}")
    print(f"Testing format: {name}")
    print(f"Message: {json.dumps(subscribe_msg)}")
    print(f"{'='*60}")

    received = []
    done = threading.Event()

    def on_open(ws):
        print(f"  [OPEN] Connected!")
        ws.send(json.dumps(subscribe_msg))
        print(f"  [SENT] Subscribe message sent")

    def on_message(ws, raw):
        print(f"  [MSG] ({len(raw)} bytes): {raw[:200]}")
        received.append(raw)
        if len(received) >= 2:
            done.set()
            ws.close()

    def on_error(ws, e):
        print(f"  [ERR] {e}")
        done.set()

    def on_close(ws, code, msg):
        print(f"  [CLOSE] code={code}")
        done.set()

    ws = websocket.WebSocketApp(
        RTDS_URL,
        on_open=on_open,
        on_message=on_message,
        on_error=on_error,
        on_close=on_close,
    )
    t = threading.Thread(target=lambda: ws.run_forever(ping_interval=5), daemon=True)
    t.start()

    # Tunggu max 12 detik per format
    done.wait(timeout=12)

    if received:
        print(f"  ✓ BERHASIL: Terima {len(received)} pesan!")
        return True
    else:
        print(f"  ✗ GAGAL: Tidak ada pesan dalam 12 detik")
        ws.close()
        return False


def main():
    print("=" * 60)
    print("  POLYMARKET RTDS SUBSCRIBE FORMAT DEBUG")
    print("=" * 60)

    working = []
    for name, msg in SUBSCRIBE_FORMATS.items():
        ok = test_format(name, msg)
        if ok:
            working.append(name)
        time.sleep(1)  # jeda antar koneksi

    print(f"\n{'='*60}")
    print("HASIL:")
    if working:
        for w in working:
            print(f"  ✓ {w}")
    else:
        print("  ✗ Tidak ada format yang berhasil!")
        print()
        print("  Kemungkinan penyebab lain:")
        print("  1. Chainlink stream mungkin jarang update (hanya update saat harga berubah cukup besar)")
        print("  2. Coba tunggu lebih lama (30+ detik) untuk format A atau B")
        print("  3. Coba format D (Binance) sebagai fallback untuk current price")
    print("=" * 60)


if __name__ == "__main__":
    main()
