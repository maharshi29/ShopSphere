"""Regression checks for the storefront and identity endpoints."""

import uuid

import pytest
from redis.exceptions import RedisError

from app.config import cfg
from app.core import cache


async def test_storefront_policy_and_hosts(client):
    for host in ("localhost", "127.0.0.1:8000", "api:8000"):
        response = await client.get(f"http://{host}/")
        assert response.status_code == 200
        policy = response.headers["content-security-policy"]
        assert "default-src 'self'" in policy
        assert "frame-ancestors 'none'" in policy
        assert "unsafe-inline" not in policy
        assert response.headers["x-content-type-options"] == "nosniff"
    assert (await client.get("http://untrusted.example/")).status_code == 400
    assert (await client.get("http://test/docs")).status_code == 200


def test_configuration_redacts_credentials():
    for value in (cfg.secret, cfg.demo_password, cfg.metrics_token, cfg.redis_url):
        assert value not in repr(cfg)


async def test_unknown_login_has_generic_failure(client, monkeypatch):
    verified = []

    async def mismatch(encoded, raw):
        verified.append(bool(encoded))
        return False

    monkeypatch.setattr("app.auth.matches", mismatch)
    for account in ("unknown", "buyer99"):
        response = await client.post(
            "auth/login",
            json={"email": f"{account}@example.com", "password": uuid.uuid4().hex},
        )
        assert response.status_code == 401
        assert response.json()["error"]["message"] == "Invalid credentials"
    assert verified == [True, True]


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("cart/guest", None),
        ("auth/forgot", {"email": "buyer1@example.com"}),
        ("auth/reset", {"token": "invalid", "password": "temporary-value"}),
        ("auth/verify", {"token": "invalid"}),
        ("auth/refresh", {"token": "invalid"}),
    ],
)
async def test_public_writes_require_rate_limiter(client, monkeypatch, path, body):
    def offline():
        raise RedisError()

    monkeypatch.setattr(cache, "pipeline", offline)
    response = await client.post(path, json=body)
    assert response.status_code == 503
    assert response.json()["error"]["message"] == "Rate limiter unavailable"
