"""Network calls run outside checkout and settlement transactions."""

import hmac
import re
from typing import Protocol

import httpx
from fastapi import HTTPException

from .config import cfg
from .core import require


class PaymentProvider(Protocol):
    async def create(self, oid: int, amount: int) -> str: ...
    async def refund(self, payment: str, amount: int, key: str) -> dict: ...


class LocalMockPaymentProvider:
    async def create(self, oid: int, amount: int) -> str:
        return f"mock_{oid}"

    async def refund(self, payment: str, amount: int, key: str) -> dict:
        return dict(status="processed", amount=amount, id=key)


def sandbox_ready() -> bool:
    return bool(
        cfg.mode != "production"
        and cfg.razor_key.startswith("rzp_test_")
        and cfg.razor_secret
        and cfg.webhook_secret
    )


class RazorpaySandboxProvider:
    async def request(
        self, path: str, body: dict | None = None, key: str | None = None
    ) -> dict:
        require(
            sandbox_ready(),
            "Sandbox unavailable",
            503,
        )
        async with httpx.AsyncClient(
            base_url="https://api.razorpay.com/v1/",
            auth=(cfg.razor_key, cfg.razor_secret),
            timeout=10,
        ) as client:
            try:
                response = (
                    await client.post(
                        path,
                        json=body,
                        headers={"X-Refund-Idempotency": key} if key else {},
                    )
                    if body
                    else await client.get(path)
                )
                response.raise_for_status()
                data = response.json()
                require(isinstance(data, dict), "Invalid gateway response", 502)
                return data
            except (httpx.HTTPError, ValueError):
                raise HTTPException(
                    502, "Gateway unavailable. Check reconciliation before retrying."
                ) from None

    async def create(self, oid: int, amount: int, receipt: str | None = None) -> str:
        receipt = receipt or f"shop-{oid}"
        data = await self.request(
            "orders", dict(amount=amount, currency="INR", receipt=receipt)
        )
        return self.reference(data, amount, receipt)

    @staticmethod
    def reference(data: dict, amount: int, receipt: str) -> str:
        ref = data.get("id")
        require(
            isinstance(ref, str)
            and re.fullmatch(r"order_[A-Za-z0-9]+", ref)
            and data.get("receipt") == receipt
            and data.get("amount") == amount
            and data.get("currency") == "INR",
            "Unexpected gateway order",
            502,
        )
        return str(ref)

    async def refund(self, payment: str, amount: int, key: str) -> dict:
        return await self.request(
            f"payments/{payment}/refund", dict(amount=amount, receipt=key), key
        )


def signed(body: bytes, secret: str) -> str:
    return hmac.digest(secret.encode(), body, "sha256").hex()


class Courier(Protocol):
    def ship(self, oid: int, method: str) -> tuple[str, int]: ...


class LocalCourier:
    def ship(self, oid: int, method: str) -> tuple[str, int]:
        return f"SS-IN-{oid:08}", 2 if method == "express" else 5
