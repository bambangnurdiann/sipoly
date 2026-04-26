import os
from dotenv import load_dotenv
load_dotenv()

print("=" * 60)
print("  TEST KONEKSI & KONFIGURASI")
print("=" * 60)

# 1. Test harga BTC via Chainlink
print("\n[1] Test harga BTC (Chainlink on-chain + fallback)...")
from chainlink_price import get_btc_price, _from_chainlink_onchain, _from_binance, _from_kraken

btc_chain = _from_chainlink_onchain()
btc_binance = _from_binance()
btc_kraken  = _from_kraken()

print(f"  Chainlink on-chain: {'$' + f'{btc_chain:,.2f}' if btc_chain else 'GAGAL (cek RPC)'}")
print(f"  Binance (fallback) : {'$' + f'{btc_binance:,.2f}' if btc_binance else 'GAGAL'}")
print(f"  Kraken  (fallback) : {'$' + f'{btc_kraken:,.2f}' if btc_kraken else 'GAGAL'}")

final_price = get_btc_price()
if final_price:
    print(f"  => Harga final: ${final_price:,.2f} ✓")
else:
    print("  => GAGAL ambil harga BTC!")

import requests

# 2. Test Gamma API
print("\n[2] Test Gamma API - fetch btc-updown-5m by slug...")
import time
now_ts = int(time.time())
base_ts = (now_ts // 300) * 300

found_event = None
for offset in [0, 300, -300]:
    ts = base_ts + offset
    slug = f"btc-updown-5m-{ts}"
    try:
        resp = requests.get(f"https://gamma-api.polymarket.com/events/slug/{slug}", timeout=10)
        if resp.status_code == 200:
            data = resp.json()
            found_event = data
            print(f"  => Event ditemukan: {slug} ✓")
            print(f"     Title  : {data.get('title', '?')}")
            markets = data.get("markets", [])
            print(f"     Markets: {len(markets)}")
            if markets:
                import json
                m = markets[0]
                clob_raw = m.get("clobTokenIds", "")
                outcomes_raw = m.get("outcomes", "")
                threshold = m.get("groupItemThreshold")
                print(f"     clobTokenIds     : {clob_raw[:60]}...")
                print(f"     outcomes         : {outcomes_raw}")
                print(f"     groupItemThreshold (beat price): {threshold}")
            break
        else:
            print(f"  {slug} -> {resp.status_code}")
    except Exception as e:
        print(f"  Error: {e}")

if not found_event:
    print("  => Tidak ada event btc-updown-5m aktif saat ini.")

# 3. Test CLOB API
print("\n[3] Test CLOB API (server time)...")
try:
    resp = requests.get("https://clob.polymarket.com/time", timeout=5)
    resp.raise_for_status()
    data = resp.json()
    # server time bisa berupa int langsung atau dict
    if isinstance(data, dict):
        server_time = data.get("time") or data.get("timestamp") or data.get("server_time")
    else:
        server_time = data
    print(f"  => Server time: {server_time} ✓")
except Exception as e:
    print(f"  => GAGAL: {e}")

# 4. Cek .env
print("\n[4] Cek konfigurasi .env...")
PRIVATE_KEY    = os.getenv("PRIVATE_KEY", "")
FUNDER_ADDRESS = os.getenv("FUNDER_ADDRESS", "")
BET_AMOUNT     = os.getenv("BET_AMOUNT", "1.0")
DRY_RUN        = os.getenv("DRY_RUN", "true")

print(f"  PRIVATE_KEY   : {'SET (' + PRIVATE_KEY[:6] + '...)' if PRIVATE_KEY else 'BELUM DISET ⚠️'}")
print(f"  FUNDER_ADDRESS: {'SET (' + FUNDER_ADDRESS[:8] + '...)' if FUNDER_ADDRESS else 'BELUM DISET ⚠️'}")
print(f"  BET_AMOUNT    : ${BET_AMOUNT}")
print(f"  DRY_RUN       : {DRY_RUN}")
print(f"  POLY_API_KEY  : {'SET' if os.getenv('POLY_API_KEY') else 'Akan di-derive otomatis'}")

# 5. Test Market Finder
print("\n[5] Test Market Finder (btc-updown-5m slug)...")
try:
    from market_finder import MarketFinder
    finder = MarketFinder()
    market = finder.find_btc_window_market()
    if market:
        print(f"  => Market ditemukan: {market['question'][:70]} ✓")
        print(f"     Slug      : {market['slug']}")
        print(f"     Token UP  : {market['token_up'][:30]}...")
        print(f"     Token DOWN: {market['token_down'][:30]}...")
        beat_str = f"${market['beat_price']:,.2f}" if market['beat_price'] else 'N/A (akan ambil dari Chainlink)'
        print(f"     Beat Price: {beat_str}")
        end_time = market.get('end_time')
        if end_time:
            remaining = end_time - time.time()
            print(f"     Sisa waktu: {remaining:.0f} detik")
    else:
        print("  => Tidak ada market btc-updown-5m aktif saat ini.")
        print("     (Normal jika tidak ada window yang sedang berjalan)")
except Exception as e:
    print(f"  => GAGAL: {e}")
    import traceback
    traceback.print_exc()

print("\n" + "=" * 60)
print("  TEST SELESAI")
print("=" * 60)
