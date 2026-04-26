"""
Konfigurasi Bot
Semua setting bisa diubah via environment variable atau langsung di sini.
"""

import os
from dotenv import load_dotenv

load_dotenv()


class Config:
    # ─── Wallet / Auth ───────────────────────────────────────────────
    PRIVATE_KEY: str = os.getenv("PRIVATE_KEY", "")
    FUNDER_ADDRESS: str = os.getenv("FUNDER_ADDRESS", "")

    # Jika sudah punya API creds, isi di sini / .env
    # Jika kosong, bot akan auto-derive dari private key saat startup
    API_KEY: str = os.getenv("POLY_API_KEY", "")
    API_SECRET: str = os.getenv("POLY_API_SECRET", "")
    API_PASSPHRASE: str = os.getenv("POLY_API_PASSPHRASE", "")

    # 0 = EOA, 1 = POLY_PROXY, 2 = GNOSIS_SAFE
    # Gunakan 2 (Gnosis Safe) untuk user yang login via Polymarket.com biasa
    SIGNATURE_TYPE: int = int(os.getenv("SIGNATURE_TYPE", "2"))

    # ─── Strategi Sniper ─────────────────────────────────────────────
    # Jumlah USDC yang dibet per window (dalam USD)
    BET_AMOUNT: float = float(os.getenv("BET_AMOUNT", "1.0"))

    # Jarak minimum BTC vs beat price untuk bet
    # FIX: Default diturunkan dari $25 ke $5.
    # $25 terlalu besar untuk periode BTC low-volatility (harga bisa hanya bergerak $2-5
    # dalam 5 menit). Sesuaikan via env BEAT_DISTANCE jika ingin lebih konservatif.
    BEAT_DISTANCE: float = float(os.getenv("BEAT_DISTANCE", "5.0"))

    # Window entry: bot aktif bet di antara TIME_ENTRY_MIN dan TIME_ENTRY_MAX detik terakhir
    TIME_ENTRY_MAX: int = int(os.getenv("TIME_ENTRY_MAX", "30"))
    TIME_ENTRY_MIN: int = int(os.getenv("TIME_ENTRY_MIN", "7"))

    # ─── Mode ────────────────────────────────────────────────────────
    # DRY_RUN=True  -> simulasi saja, tidak kirim order ke Polymarket
    # DRY_RUN=False -> live trading sungguhan
    DRY_RUN: bool = os.getenv("DRY_RUN", "true").lower() in ("true", "1", "yes")

    # ─── Logging ─────────────────────────────────────────────────────
    LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO")
    LOG_FILE: str = os.getenv("LOG_FILE", "logs/bot.log")

    def validate(self):
        """Validasi konfigurasi wajib."""
        errors = []
        if not self.PRIVATE_KEY:
            errors.append("PRIVATE_KEY harus diisi di .env")
        if not self.FUNDER_ADDRESS:
            errors.append("FUNDER_ADDRESS harus diisi di .env")
        if self.BET_AMOUNT <= 0:
            errors.append("BET_AMOUNT harus > 0")
        if self.BEAT_DISTANCE <= 0:
            errors.append("BEAT_DISTANCE harus > 0")
        if errors:
            raise ValueError("Konfigurasi tidak valid:\n" + "\n".join(f"  - {e}" for e in errors))
