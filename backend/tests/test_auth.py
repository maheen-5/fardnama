"""Sign-up, login, lockout, rate limits, refresh rotation, logout and route protection."""
import time
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.auth import passwords, tokens
from app.auth.passwords import PasswordPolicyError, check_policy
from app.auth.service import AuthService
from app.database.orm import RefreshTokenRow, UserRow
from app.main import app
from conftest import TEST_PASSWORD, sign_in

PUBLIC = {("POST", "/api/auth/signup"), ("POST", "/api/auth/login"),
          ("POST", "/api/auth/refresh")}
SOME_UUID = "6f9619ff-8b86-4011-b42d-00c04fc964ff"


@pytest.fixture()
def client(app_runtime):
    return TestClient(app)


def signup(client, email="victim@example.org", password=TEST_PASSWORD):
    return client.post("/api/auth/signup", json={"email": email, "password": password})


def login(client, email="victim@example.org", password=TEST_PASSWORD):
    return client.post("/api/auth/login", json={"email": email, "password": password})


def refresh_cookie(response) -> str:
    header = response.headers["set-cookie"]
    assert header.startswith("fardnama_refresh=")
    return header.split(";", 1)[0].split("=", 1)[1]


def refresh(client, token):
    return client.post("/api/auth/refresh", headers={"Cookie": f"fardnama_refresh={token}"})


def bearer(response) -> dict:
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


# ---- password policy ----------------------------------------------------------------------
@pytest.mark.parametrize("password", [
    "short", "x" * 129, "password123", "Pakistan123", "aaaaaaaaaaaa", "ababababababab",
])
def test_policy_rejects_weak_passwords(password):
    with pytest.raises(PasswordPolicyError):
        check_policy(password, "someone@example.org")


def test_policy_rejects_the_email_and_accepts_a_good_password():
    with pytest.raises(PasswordPolicyError):
        check_policy("Someone@Example.org", "someone@example.org")
    check_policy("purple-monsoon-kite-41", "someone@example.org")


def test_passwords_are_stored_as_argon2id_only(client, app_runtime):
    assert signup(client).status_code == 201
    with app_runtime.session_factory() as session:
        user = session.execute(select(UserRow)).scalar_one()
    assert user.password_hash.startswith("$argon2id$")
    assert TEST_PASSWORD not in user.password_hash
    assert passwords.verify_password(user.password_hash, TEST_PASSWORD)


# ---- sign-up ------------------------------------------------------------------------------
def test_signup_creates_a_victim_and_signs_in(client):
    resp = signup(client, email="  Victim@Example.ORG ")
    assert resp.status_code == 201
    body = resp.json()
    assert body["user"]["email"] == "victim@example.org"
    assert body["user"]["role"] == "victim"
    assert body["token_type"] == "bearer" and body["expires_in"] == 900
    cookie = resp.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie and "path=/api/auth" in cookie
    me = client.get("/api/auth/me", headers=bearer(resp))
    assert me.status_code == 200 and me.json()["role"] == "victim"


def test_signup_cannot_create_an_admin(client):
    resp = client.post("/api/auth/signup", json={
        "email": "boss@example.org", "password": TEST_PASSWORD, "role": "admin"})
    assert resp.status_code == 201 and resp.json()["user"]["role"] == "victim"


def test_signup_rejects_weak_password_bad_email_and_duplicates(client):
    assert signup(client, password="password123").status_code == 400
    assert signup(client, email="not-an-email").status_code == 400
    assert signup(client).status_code == 201
    assert signup(client, email="VICTIM@example.org").status_code == 409


def test_signup_is_rate_limited(client):
    codes = [signup(client, email="same@example.org", password="weak").status_code
             for _ in range(6)]
    assert codes[:5] == [400] * 5 and codes[5] == 429


# ---- login --------------------------------------------------------------------------------
def test_login_with_the_right_password(client):
    signup(client)
    resp = login(client, email="VICTIM@example.org")
    assert resp.status_code == 200 and resp.json()["user"]["email"] == "victim@example.org"


def test_unknown_email_and_wrong_password_give_the_same_answer(client):
    signup(client)
    unknown = login(client, email="nobody@example.org")
    wrong = login(client, password="not-the-password")
    assert unknown.status_code == wrong.status_code == 401
    assert unknown.json() == wrong.json()


def test_unknown_email_still_runs_a_password_check(client, monkeypatch):
    calls = []
    monkeypatch.setattr(passwords, "verify_dummy", lambda pw: calls.append(1))
    assert login(client, email="nobody@example.org").status_code == 401
    assert calls == [1]


def test_five_failures_lock_the_account_for_15_minutes(client, app_runtime):
    signup(client)
    for _ in range(5):
        assert login(client, password="wrong-password-123").status_code == 401
    assert login(client).status_code == 401  # right password, but locked
    with app_runtime.session_factory.begin() as session:
        user = session.execute(select(UserRow)).scalar_one()
        until = user.locked_until.replace(tzinfo=user.locked_until.tzinfo or timezone.utc)
        assert timedelta(minutes=14) < until - datetime.now(timezone.utc) <= timedelta(minutes=15)
        user.locked_until = datetime.now(timezone.utc) - timedelta(seconds=1)  # time passes
    assert login(client).status_code == 200


def test_login_is_rate_limited_per_ip_and_email(client):
    signup(client)
    codes = [login(client, password=f"wrong-{n}-password").status_code for n in range(11)]
    assert 429 in codes
    assert login(client, email="other@example.org").status_code == 401  # other key, not 429


def test_passwords_and_tokens_are_not_logged(client, caplog):
    with caplog.at_level("DEBUG"):
        resp = signup(client)
        login(client, password="wrong-but-secret-pw")
    text = caplog.text
    assert TEST_PASSWORD not in text and "wrong-but-secret-pw" not in text
    assert resp.json()["access_token"] not in text


# ---- tokens -------------------------------------------------------------------------------
def test_access_token_claims(client):
    body = signup(client).json()
    claims = jwt.decode(body["access_token"], tokens.get_secret(), algorithms=["HS256"],
                        issuer="fardnama")
    assert set(claims) >= {"sub", "role", "tv", "exp", "iat", "jti"}
    assert claims["exp"] - claims["iat"] == 15 * 60
    assert claims["sub"] == body["user"]["id"] and claims["role"] == "victim"


@pytest.mark.parametrize("token", [
    "not-a-jwt",
    jwt.encode({"sub": "x", "role": "admin", "tv": 0, "iat": 1, "exp": 4102444800, "jti": "j",
                "iss": "fardnama"}, "a-different-secret-that-is-long-enough!!", "HS256"),
])
def test_forged_or_garbage_tokens_are_401(client, token):
    resp = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 401


def test_expired_access_token_is_401(client):
    user = signup(client).json()["user"]
    old = tokens.issue_access_token(user["id"], "victim", 0, now=time.time() - 3600)
    assert client.get("/api/auth/me",
                      headers={"Authorization": f"Bearer {old}"}).status_code == 401


def test_refresh_rotates_the_token(client, app_runtime):
    first = signup(client)
    token1 = refresh_cookie(first)
    second = refresh(client, token1)
    assert second.status_code == 200
    token2 = refresh_cookie(second)
    assert token2 != token1
    assert client.get("/api/auth/me", headers=bearer(second)).status_code == 200
    with app_runtime.session_factory() as session:
        rows = session.execute(select(RefreshTokenRow)).scalars().all()
    assert len(rows) == 2 and len({r.family_id for r in rows}) == 1
    assert all(token1 != r.token_sha256 and token2 != r.token_sha256 for r in rows)


def test_reusing_a_refresh_token_revokes_the_family(client, app_runtime):
    token1 = refresh_cookie(signup(client))
    token2 = refresh_cookie(refresh(client, token1))
    assert refresh(client, token1).status_code == 401   # replayed: treated as stolen
    assert refresh(client, token2).status_code == 401   # the whole family is gone
    with app_runtime.session_factory() as session:
        assert all(r.revoked_at is not None
                   for r in session.execute(select(RefreshTokenRow)).scalars())


def test_refresh_without_or_with_unknown_cookie_is_401(client):
    assert client.post("/api/auth/refresh").status_code == 401
    assert refresh(client, "made-up").status_code == 401


def test_expired_refresh_token_is_401(client, app_runtime):
    token = refresh_cookie(signup(client))
    with app_runtime.session_factory.begin() as session:
        row = session.execute(select(RefreshTokenRow)).scalar_one()
        row.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    assert refresh(client, token).status_code == 401


def test_logout_ends_every_session(client):
    first = signup(client)
    token = refresh_cookie(first)
    other_device = login(client)
    resp = client.post("/api/auth/logout", headers=bearer(first))
    assert resp.status_code == 204
    assert "fardnama_refresh=" in resp.headers["set-cookie"]  # cookie cleared
    assert client.get("/api/auth/me", headers=bearer(first)).status_code == 401
    assert client.get("/api/auth/me", headers=bearer(other_device)).status_code == 401
    assert refresh(client, token).status_code == 401


def test_password_reset_signs_out(client, app_runtime):
    first = signup(client)
    with app_runtime.session_factory.begin() as session:
        service = AuthService(session)
        service.set_password(service.find_user("victim@example.org"), "brand-new-passphrase")
    assert client.get("/api/auth/me", headers=bearer(first)).status_code == 401
    assert login(client, password="brand-new-passphrase").status_code == 200


def test_missing_jwt_secret_outside_development_is_503(client, monkeypatch, tmp_path):
    import app.config

    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("FARDNAMA_JWT_SECRET_FILE", str(tmp_path / "missing"))
    app.config.get_settings.cache_clear()
    tokens.reset_secret()
    try:
        assert signup(client).status_code == 503
    finally:
        app.config.get_settings.cache_clear()


# ---- route protection ---------------------------------------------------------------------
def _api_routes():
    """(METHOD, path) of every documented /api route (routers may be nested, so the OpenAPI
    schema is the reliable list)."""
    for path, operations in app.openapi()["paths"].items():
        if path.startswith("/api/") and not path.startswith("/api/inspector"):
            for method in operations:
                yield method.upper(), path


def test_every_api_route_except_the_public_ones_needs_a_token(client):
    checked = 0
    for method, path in _api_routes():
        if (method, path) in PUBLIC:
            continue
        url = path.replace("{case_id}", SOME_UUID).replace("{evidence_id}", SOME_UUID)
        resp = client.request(method, url)
        assert resp.status_code == 401, f"{method} {path} answered {resp.status_code}"
        checked += 1
    assert checked >= 20


def test_health_needs_no_token_and_shows_no_detail(client):
    body = client.get("/health").json()
    assert set(body) == {"status", "ocr", "classifier_loaded", "database", "storage",
                         "anchoring"}
    assert all(isinstance(v, (str, bool)) for v in body.values())


def test_victim_gets_403_on_admin_routes(client):
    headers, _ = sign_in(client)
    checked = 0
    for method, path in _api_routes():
        if path.startswith("/api/admin"):
            url = path.replace("{case_id}", SOME_UUID)
            assert client.request(method, url, headers=headers).status_code == 403, path
            checked += 1
    assert checked >= 5


def test_security_headers_and_cors(client):
    resp = client.options("/api/auth/login", headers={
        "Origin": "http://localhost:5000", "Access-Control-Request-Method": "POST"})
    assert resp.headers["access-control-allow-origin"] == "http://localhost:5000"
    assert resp.headers["access-control-allow-credentials"] == "true"
    evil = client.options("/api/auth/login", headers={
        "Origin": "http://evil.example", "Access-Control-Request-Method": "POST"})
    assert "access-control-allow-origin" not in evil.headers
    got = client.get("/health")
    assert got.headers["x-content-type-options"] == "nosniff"
    assert got.headers["x-frame-options"] == "DENY"
    assert got.headers["cache-control"] == "no-store"
    assert got.headers["referrer-policy"] == "no-referrer"
