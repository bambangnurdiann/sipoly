"""
Wrapper untuk Polymarket CLOB Client & API publik.
Semua komunikasi ke Polymarket melalui file ini.
"""

import time
import logging
import requests
from typing import Optional, Dict, Any

from py_clob_client.client import ClobClient
from py_clob_client.clob_types import ApiCreds, OrderArgs, OrderType
from py_clob_client.constants import POLYGON

logger = logging.getLogger("polymarket_client")

GAMMA_API = "https://gamma-api.polymarket.com"
CLOB_API  = "https://clob.polymarket.com"
DATA_API  = "https://data-api.polymarket.com"


class PolymarketClient:
    """
    Client terpadu untuk Polymarket:
    - Auth & order via py-clob-client (CLOB API)
    - Market discovery via Gamma API (public)
    - Pricing via CLOB API (public)
    """

    def __init__(
        self,
        private_key: str,
        funder: str,
        signature_type: int = 2,
        api_key: str = "",
        api_secret: str = "",
        api_passphrase: str = "",
    ):
        self.funder = funder
        self.private_key = private_key
        self.signature_type = signature_type

        # Inisialisasi ClobClient tanpa creds dulu (untuk derive)
        self._base_client = ClobClient(
            host=CLOB_API,
            chain_id=POLYGON,
            key=private_key,
            signature_type=signature_type,
            funder=funder,
        )

        # Derive / ambil API creds
        creds = self._load_or_derive_creds(api_key, api_secret, api_passphrase)

        # Re-init dengan creds lengkap
        self.clob = ClobClient(
            host=CLOB_API,
            chain_id=POLYGON,
            key=private_key,
            creds=creds,
            signature_type=signature_type,
            funder=funder,
        )
        logger.info(f"ClobClient siap. API Key: {creds.api_key[:8]}...")

    # ─── Auth ─────────────────────────────────────────────────────────

    def _load_or_derive_creds(
        self, api_key: str, api_secret: str, api_passphrase: str
    ) -> ApiCreds:
        if api_key and api_secret and api_passphrase:
            logger.info("Menggunakan API creds dari environment.")
            return ApiCreds(
                api_key=api_key,
                api_secret=api_secret,
                api_passphrase=api_passphrase,
            )
        logger.info("Tidak ada API creds di env. Derive dari private key...")
        creds = self._base_client.create_or_derive_api_creds()
        logger.info(f"API creds berhasil di-derive. Key: {creds.api_key[:8]}...")
        return creds

    # ─── Market Data (Gamma API - public) ────────────────────────────

    def search_markets(self, query: str, limit: int = 20) -> list:
        """Cari market berdasarkan keyword."""
        url = f"{GAMMA_API}/markets"
        params = {"q": query, "limit": limit, "active": "true", "closed": "false"}
        resp = requests.get(url, params=params, timeout=10)
        resp.raise_for_status()
        return resp.json()

    def get_market_by_slug(self, slug: str) -> Optional[Dict]:
        """Ambil detail market by slug."""
        url = f"{GAMMA_API}/markets/{slug}"
        resp = requests.get(url, timeout=10)
        if resp.status_code == 404:
            return None
        resp.raise_for_status()
        return resp.json()

    def get_events(self, params: dict = None) -> list:
        """Ambil daftar event aktif."""
        url = f"{GAMMA_API}/events"
        base_params = {"active": "true", "closed": "false", "limit": 50}
        if params:
            base_params.update(params)
        resp = requests.get(url, params=base_params, timeout=10)
        resp.raise_for_status()
        return resp.json()

    # ─── Pricing (CLOB API - public) ──────────────────────────────────

    def get_market_price(self, token_id: str) -> Optional[float]:
        """Ambil harga terkini untuk token (YES/NO outcome)."""
        url = f"{CLOB_API}/price"
        params = {"token_id": token_id, "side": "BUY"}
        try:
            resp = requests.get(url, params=params, timeout=5)
            resp.raise_for_status()
            data = resp.json()
            return float(data.get("price", 0))
        except Exception as e:
            logger.warning(f"Gagal ambil harga token {token_id}: {e}")
            return None

    def get_midpoint_price(self, token_id: str) -> Optional[float]:
        """Ambil midpoint price token."""
        url = f"{CLOB_API}/midpoint"
        params = {"token_id": token_id}
        try:
            resp = requests.get(url, params=params, timeout=5)
            resp.raise_for_status()
            data = resp.json()
            return float(data.get("mid", 0))
        except Exception as e:
            logger.warning(f"Gagal ambil midpoint {token_id}: {e}")
            return None

    def get_last_trade_price(self, token_id: str) -> Optional[float]:
        """Ambil last trade price token."""
        url = f"{CLOB_API}/last-trade-price"
        params = {"token_id": token_id}
        try:
            resp = requests.get(url, params=params, timeout=5)
            resp.raise_for_status()
            data = resp.json()
            return float(data.get("price", 0))
        except Exception as e:
            logger.warning(f"Gagal ambil last trade price {token_id}: {e}")
            return None

    def get_orderbook(self, token_id: str) -> Optional[Dict]:
        """Ambil order book untuk token."""
        url = f"{CLOB_API}/book"
        params = {"token_id": token_id}
        try:
            resp = requests.get(url, params=params, timeout=5)
            resp.raise_for_status()
            return resp.json()
        except Exception as e:
            logger.warning(f"Gagal ambil orderbook {token_id}: {e}")
            return None

    def get_server_time(self) -> int:
        """Ambil server time Polymarket (Unix timestamp)."""
        url = f"{CLOB_API}/time"
        resp = requests.get(url, timeout=5)
        resp.raise_for_status()
        return int(resp.json().get("time", time.time()))

    # ─── Trading (CLOB API - authenticated) ───────────────────────────

    def place_market_order(
        self,
        token_id: str,
        amount_usdc: float,
        side: str = "BUY",
    ) -> Dict[str, Any]:
        """
        Place market order (FOK = Fill Or Kill, langsung eksekusi).
        
        Args:
            token_id   : Token ID outcome yang ingin dibeli (UP atau DOWN)
            amount_usdc: Jumlah USDC yang digunakan
            side       : "BUY" (default untuk bet)
        
        Returns:
            Response dari Polymarket API
        """
        # Ambil harga terbaik saat ini
        price = self.get_midpoint_price(token_id)
        if not price or price <= 0:
            raise ValueError(f"Harga tidak valid untuk token {token_id}: {price}")

        # Hitung jumlah kontrak
        size = round(amount_usdc / price, 2)
        if size < 1:
            size = 1.0

        logger.info(f"[ORDER] token={token_id[:16]}... side={side} price={price:.4f} size={size} amount=${amount_usdc}")

        order_args = OrderArgs(
            token_id=token_id,
            price=price,
            size=size,
            side=side,
        )
        resp = self.clob.create_and_post_order(order_args, {"neg_risk": False})
        return resp

    def get_user_positions(self) -> list:
        """Ambil posisi aktif user."""
        url = f"{DATA_API}/positions"
        params = {"user": self.funder}
        try:
            resp = requests.get(url, params=params, timeout=10)
            resp.raise_for_status()
            return resp.json()
        except Exception as e:
            logger.warning(f"Gagal ambil posisi: {e}")
            return []

    def get_user_balance(self) -> Optional[float]:
        """Ambil saldo USDC user (approximasi dari posisi)."""
        try:
            resp = self.clob.get_balance_allowance()
            balance = resp.get("balance", {})
            usdc = float(balance.get("USDC", 0)) / 1e6
            return usdc
        except Exception as e:
            logger.warning(f"Gagal ambil balance: {e}")
            return None
