"""
Script Utilitas: Derive API Credentials dari Private Key
Jalankan sekali untuk mendapatkan API Key, Secret, Passphrase
lalu simpan di .env
"""

import os
from dotenv import load_dotenv
from py_clob_client.client import ClobClient
from py_clob_client.constants import POLYGON

load_dotenv()

PRIVATE_KEY    = os.getenv("PRIVATE_KEY", "")
FUNDER_ADDRESS = os.getenv("FUNDER_ADDRESS", "")
SIGNATURE_TYPE = int(os.getenv("SIGNATURE_TYPE", "2"))


def main():
    if not PRIVATE_KEY:
        print("ERROR: PRIVATE_KEY belum diset di .env")
        return

    print("Menghubungkan ke Polymarket CLOB API...")
    client = ClobClient(
        host="https://clob.polymarket.com",
        chain_id=POLYGON,
        key=PRIVATE_KEY,
        signature_type=SIGNATURE_TYPE,
        funder=FUNDER_ADDRESS or None,
    )

    print("Derive / Create API credentials...")
    creds = client.create_or_derive_api_creds()

    print("\n" + "=" * 60)
    print("  API CREDENTIALS BERHASIL")
    print("=" * 60)
    print(f"POLY_API_KEY={creds.api_key}")
    print(f"POLY_API_SECRET={creds.api_secret}")
    print(f"POLY_API_PASSPHRASE={creds.api_passphrase}")
    print("=" * 60)
    print("\nSalin nilai di atas ke file .env Anda.")


if __name__ == "__main__":
    main()
