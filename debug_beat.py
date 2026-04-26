# debug_beat.py — jalankan sekali untuk lihat raw API response
import requests, json

slug = "btc-updown-5m-1777187400"
r = requests.get(f"https://gamma-api.polymarket.com/events/slug/{slug}")
data = r.json()

print("=== EVENT LEVEL FIELDS ===")
for k, v in data.items():
    if k != "markets":
        print(f"  {k}: {v}")

print("\n=== MARKET[0] ALL FIELDS ===")
m = data.get("markets", [{}])[0]
for k, v in m.items():
    print(f"  {k}: {v}")