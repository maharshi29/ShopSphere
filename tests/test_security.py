"""Regression checks for the storefront and identity endpoints."""

import uuid

import pytest
from redis.exceptions import RedisError

from app.config import cfg
from app.core import cache
from scripts.acceptance import png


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


async def test_profile_media_requires_current_owner(client):
    async def sign_in(email):
        response = await client.post(
            "auth/login", json={"email": email, "password": cfg.demo_password}
        )
        assert response.status_code == 200
        return {"Authorization": "Bearer " + response.json()["access_token"]}

    async def upload(headers):
        return await client.post(
            "users/photo", headers=headers, files={"file": ("photo.png", png())}
        )

    owner = await sign_in("buyer86@example.com")
    other = await sign_in("buyer87@example.com")
    first = await upload(owner)
    assert first.status_code == 200
    url = "http://test" + first.json()["photo"]
    assert (await client.get(url)).status_code == 404
    assert (await client.get(url, headers=other)).status_code == 404
    assert (await client.get(url, headers=owner)).content == png()
    replacement = await upload(owner)
    assert replacement.status_code == 200
    assert (await client.get(url, headers=owner)).status_code == 404
    await client.post("auth/logout", headers=owner)
    url = "http://test" + replacement.json()["photo"]
    assert (await client.get(url, headers=owner)).status_code == 401


async def test_reject_ambiguous_authorization(client):
    headers = [("Authorization", "Bearer " + cfg.metrics_token)] * 2
    assert (await client.get("http://test/metrics", headers=headers)).status_code == 403
    response = await client.get("users/me", headers=headers)
    assert response.status_code == 401


async def test_validation_never_echoes_input(client):
    marker = uuid.uuid4().hex
    response = await client.post(
        "auth/reset", json={marker: marker, "token": "x" * 129}
    )
    assert response.status_code == 422
    assert marker not in response.text
    assert response.json()["request_id"] == response.headers["x-request-id"]


@pytest.mark.parametrize(("length", "status"), [("invalid", 400), ("2200001", 413)])
async def test_request_length_guard(client, length, status):
    response = await client.get("products", headers={"Content-Length": length})
    assert response.status_code == status
