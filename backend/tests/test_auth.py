"""Shared-password protection."""
import pytest
from fastapi.testclient import TestClient

from app import auth
from app.config import Settings
from app.main import create_app

PROTECTED = "/api/gemini/analyze-brief"  # any /api route; body is invalid on purpose


def make(**overrides) -> TestClient:
    auth._failures.clear()
    settings = Settings(app_password="s3cret", auth_fail_delay=0, **overrides)
    return TestClient(create_app(settings))


def login(client, password="s3cret", **kw):
    return client.post("/api/auth/login", json={"password": password}, **kw)


def test_no_password_configured_means_open():
    client = TestClient(create_app(Settings(app_password=None)))
    assert client.get("/api/auth/status").json() == {"authRequired": False, "authenticated": True}
    assert client.post(PROTECTED, json={}).status_code != 401  # got past the password check


def test_blocked_without_login():
    client = make()
    r = client.post(PROTECTED, json={})
    assert r.status_code == 401 and r.json() == {"error": "Password required."}
    assert client.get("/api/health").status_code == 200  # public
    assert client.get("/api/auth/status").json() == {"authRequired": True, "authenticated": False}


def test_wrong_password():
    client = make()
    r = login(client, "nope")
    assert r.status_code == 401 and r.json() == {"error": "Wrong password."}
    assert "set-cookie" not in r.headers
    assert client.post(PROTECTED, json={}).status_code == 401


def test_login_then_access_then_logout():
    client = make()
    r = login(client)
    assert r.status_code == 200 and r.json() == {"ok": True}
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie and "secure" not in cookie
    assert client.get("/api/auth/status").json() == {"authRequired": True, "authenticated": True}
    assert client.post(PROTECTED, json={}).status_code != 401  # let through

    assert client.post("/api/auth/logout").status_code == 200
    assert client.post(PROTECTED, json={}).status_code == 401


def test_cookie_is_secure_on_https():
    client = make()
    r = login(client, headers={"x-forwarded-proto": "https"})
    assert "secure" in r.headers["set-cookie"].lower()


def test_forged_and_tampered_tokens_are_rejected():
    client = make()
    for bad in ["", "garbage", "9999999999.deadbeef", "abc.def"]:
        client.cookies.set(auth.COOKIE_NAME, bad)
        assert client.post(PROTECTED, json={}).status_code == 401
    # a real token with the expiry changed no longer matches its signature
    token = auth.make_token(Settings(app_password="s3cret"))
    _, sig = token.split(".")
    client.cookies.set(auth.COOKIE_NAME, f"9999999999.{sig}")
    assert client.post(PROTECTED, json={}).status_code == 401


def test_expired_token_is_rejected():
    s = Settings(app_password="s3cret")
    old = auth.make_token(s, now=0)
    assert not auth.token_is_valid(s, old, now=8 * 86400)
    assert auth.token_is_valid(s, old, now=6 * 86400)


def test_changing_the_password_signs_everyone_out():
    token = auth.make_token(Settings(app_password="old-password"))
    client = make()
    client.cookies.set(auth.COOKIE_NAME, token)
    assert client.post(PROTECTED, json={}).status_code == 401


def test_too_many_wrong_attempts_are_throttled():
    client = make(auth_max_failures=3)
    for _ in range(3):
        assert login(client, "nope").status_code == 401
    r = login(client, "s3cret")  # even the right password waits
    assert r.status_code == 429 and "Too many" in r.json()["error"]


def test_throttle_is_per_client_and_resets_after_success():
    client = make(auth_max_failures=3)
    for _ in range(2):
        login(client, "nope", headers={"x-forwarded-for": "1.1.1.1"})
    assert login(client, "s3cret", headers={"x-forwarded-for": "1.1.1.1"}).status_code == 200
    for _ in range(3):
        login(client, "nope", headers={"x-forwarded-for": "2.2.2.2"})
    assert login(client, "s3cret", headers={"x-forwarded-for": "1.1.1.1"}).status_code == 200
    assert login(client, "s3cret", headers={"x-forwarded-for": "2.2.2.2"}).status_code == 429


def test_login_needs_a_password_field():
    r = make().post("/api/auth/login", json={})
    assert r.status_code == 422 and "error" in r.json()


@pytest.mark.parametrize("path", ["/api/health", "/api/auth/status"])
def test_public_paths(path):
    assert make().get(path).status_code == 200
