"""Public response contracts for sensitive and monetary routes."""

from typing import Literal

from pydantic import BaseModel, Field


class SessionPair(BaseModel):
    access_token: str
    refresh_token: str
    token_type: Literal["bearer"]


class PublicProfile(BaseModel):
    id: int
    name: str
    email: str
    active: bool
    verified: bool
    role: Literal["admin", "staff", "customer"]
    preferences: dict[str, bool]
    photo: str | None


class Receipt(BaseModel):
    id: int
    total: int = Field(ge=0)


class Quote(BaseModel):
    pending_order: int | None = None
    items: list[dict]
    coupon: str | None
    subtotal: int
    discount: int
    shipping: int
    tax: int
    total: int = Field(ge=0)


class Page(BaseModel):
    items: list[dict]
    meta: dict[str, int]
