# 🤖 Polymarket BTC Sniper Bot

Bot trading otomatis untuk market prediksi **BTC UP/DOWN** di [Polymarket](https://polymarket.com), menggunakan strategi **Sniper** — masuk hanya di 7–30 detik terakhir sebelum window close.

---

## 📋 Daftar Isi

- [Konsep Strategi](#-konsep-strategi)
- [Struktur File](#-struktur-file)
- [Prasyarat](#-prasyarat)
- [Instalasi](#-instalasi)
- [Konfigurasi](#-konfigurasi)
- [Cara Menjalankan](#-cara-menjalankan)
- [Penjelasan Flow Bot](#-penjelasan-flow-bot)
- [API yang Digunakan](#-api-yang-digunakan)
- [Peringatan Risiko](#-peringatan-risiko)

---

## 🎯 Konsep Strategi

| Istilah | Penjelasan |
|---|---|
| **Beat Price** | Harga BTC tepat saat window 5 menit dimulai (patokan UP/DOWN) |
| **Window** | Satu periode 5 menit (misal 08:00–08:05 WIB) |
| **UP** | Prediksi harga BTC saat close LEBIH TINGGI dari beat price |
| **DOWN** | Prediksi harga BTC saat close LEBIH RENDAH dari beat price |
| **Odds** | Peluang menang dalam desimal (0.6 = 60% chance, payout 1.67x) |

### Filter Sniper

**Filter F1 — Time Check**
Bot hanya akan masuk jika waktu tersisa dalam window:
```
7 detik <= sisa waktu <= 30 detik
```
Artinya: bot mulai aktif cek saat tinggal 30 detik, berhenti saat tinggal 7 detik.

**Filter F2 — Beat Distance**
Arah bet ditentukan dari jarak harga BTC vs beat price:
```
BTC > beat_price + $25  →  Bet UP
BTC < beat_price - $25  →  Bet DOWN
|jarak| < $25           →  Skip (tidak bet)
```

**Kecepatan Eksekusi**
```
remaining > 35s   →  cek setiap 2 detik  (hemat resource)
remaining <= 35s  →  cek setiap 200ms    (agresif, siap eksekusi)
```

**1 Bet Per Window** — Setelah bet berhasil, bot tidak bet lagi di window yang sama.

---

## 🗂 Struktur File

```
polymarket_sniper_bot/
├── bot.py               # Entry point utama
├── config.py            # Konfigurasi dari environment variables
├── polymarket_client.py # Wrapper Polymarket API (auth + trading + data)
├── market_finder.py     # Pencari market BTC window aktif via Gamma API
├── sniper_strategy.py   # Logika strategi sniper
├── btc_price.py         # Harga BTC real-time (Binance/Kraken/CoinGecko)
├── logger.py            # Setup logging ke console & file
├── get_credentials.py   # Utility: derive API credentials
├── test_connection.py   # Test semua koneksi API sebelum live
├── requirements.txt     # Dependensi Python
├── .env.example         # Template konfigurasi
└── README.md            # Dokumentasi ini
```

---

## 🔧 Prasyarat

- Python **3.9+**
- Akun Polymarket dengan dana USDC di Polygon
- Private key wallet yang terdaftar di Polymarket
- Alamat proxy wallet (funder) dari halaman settings Polymarket

---

## 📦 Instalasi

### 1. Clone / download proyek

```bash
git clone <repo-url>
cd polymarket_sniper_bot
```

### 2. Buat virtual environment

```bash
python -m venv venv
source venv/bin/activate      # Linux/Mac
venv\Scripts\activate         # Windows
```

### 3. Install dependensi

```bash
pip install -r requirements.txt
```

---

## ⚙️ Konfigurasi

### 1. Buat file `.env`

```bash
cp .env.example .env
```

### 2. Isi nilai wajib di `.env`

```env
# Private key wallet Polygon kamu
PRIVATE_KEY=0x_your_private_key_here

# Alamat proxy wallet di Polymarket (cek di polymarket.com/settings)
FUNDER_ADDRESS=0x_your_funder_address_here
```

### 3. (Opsional) Derive API Credentials

Jika kamu belum punya API credentials, jalankan:

```bash
python get_credentials.py
```

Salin output `POLY_API_KEY`, `POLY_API_SECRET`, `POLY_API_PASSPHRASE` ke `.env` kamu.

> Jika tidak diisi, bot akan auto-derive saat pertama kali jalan (sedikit lebih lambat startup).

### 4. Pilih Signature Type

| Nilai | Untuk siapa |
|---|---|
| `0` (EOA) | Wallet MetaMask biasa, belum pernah login Polymarket.com |
| `1` (POLY_PROXY) | Login via Magic Link / Google, export PK dari Polymarket |
| `2` (GNOSIS_SAFE) | **Default** — User Polymarket.com biasa (login normal) |

Mayoritas user gunakan `SIGNATURE_TYPE=2`.

---

## 🚀 Cara Menjalankan

### Test koneksi terlebih dahulu

```bash
python test_connection.py
```

Output yang diharapkan:
```
[1] Test harga BTC...
  Binance  : $94,500.00
  => Harga final: $94,500.00 ✓

[2] Test Gamma API (market search)...
  => Ditemukan 5 market. ✓

[3] Test CLOB API (server time)...
  => Server time: 1714123456 ✓

[4] Cek konfigurasi .env...
  PRIVATE_KEY   : SET (0x1234...)
  FUNDER_ADDRESS: SET (0xabcd...)
  DRY_RUN       : true
```

### Jalankan bot (mode simulasi)

```bash
python bot.py
```

Bot berjalan dalam **DRY_RUN=true** secara default — tidak ada order sungguhan yang dikirim.

### Jalankan bot (mode live)

Setelah yakin semua OK, ubah di `.env`:

```env
DRY_RUN=false
BET_AMOUNT=1.0   # mulai kecil dulu
```

Lalu jalankan:

```bash
python bot.py
```

---

## 🔄 Penjelasan Flow Bot

```
bot.py (main loop)
│
├─ MarketFinder.find_btc_window_market()
│   └─ Gamma API: search market BTC aktif
│       └─ Parse token UP / DOWN / beat price / end time
│
└─ SniperStrategy.run_window(market)
    │
    ├─ remaining > 35s   → sleep 2s, log setiap 10s
    │
    ├─ 35s >= remaining > 30s → sleep 200ms (zona transisi)
    │
    ├─ 30s >= remaining >= 7s  → ZONA AKTIF
    │   ├─ F1: Time check ✓
    │   ├─ F2: get_btc_price() dari Binance/Kraken/CoinGecko
    │   ├─ Hitung distance = BTC - beat_price
    │   ├─ distance > +$25 → BET UP  (beli token UP)
    │   ├─ distance < -$25 → BET DOWN (beli token DOWN)
    │   └─ |distance| < $25 → SKIP
    │
    └─ remaining < 7s → terlalu mepet, skip window
```

---

## 🌐 API yang Digunakan

| API | URL | Auth | Fungsi |
|---|---|---|---|
| **Gamma API** | `gamma-api.polymarket.com` | ❌ Public | Cari market aktif, detail market |
| **CLOB API** | `clob.polymarket.com` | ✅ Required untuk trading | Harga, orderbook, place order |
| **Data API** | `data-api.polymarket.com` | ❌ Public | Posisi user |
| **Binance** | `api.binance.com` | ❌ Public | Harga BTC real-time |
| **Kraken** | `api.kraken.com` | ❌ Public | Backup harga BTC |
| **CoinGecko** | `api.coingecko.com` | ❌ Public | Backup harga BTC ke-2 |

### Autentikasi Polymarket

Polymarket menggunakan **2 level autentikasi**:

- **L1 (Private Key)**: Sign EIP-712 untuk buat/derive API credentials
- **L2 (API Key)**: HMAC-SHA256 untuk request trading

Bot menggunakan library resmi `py-clob-client` yang menangani ini secara otomatis.

---

## ⚠️ Peringatan Risiko

> **PENTING: Baca sebelum menggunakan dengan uang sungguhan**

1. **Trading prediksi mengandung risiko tinggi** — kamu bisa kehilangan seluruh modal
2. **Bot ini tidak menjamin profit** — strategi sniper sederhana, bukan strategi yang sempurna
3. **Mulai dengan DRY_RUN=true** dan pelajari perilaku bot sebelum live
4. **Mulai dengan BET_AMOUNT kecil** ($1–$5) saat pertama kali live
5. **Jaga keamanan private key** — JANGAN pernah share atau commit ke git
6. **Cek ketersediaan layanan Polymarket** di wilayah kamu: [docs.polymarket.com/api-reference/geoblock](https://docs.polymarket.com/api-reference/geoblock)

---

## 📝 Lisensi

Proyek ini untuk keperluan edukasi. Gunakan dengan bijak dan tanggung jawab penuh ada di pengguna.
