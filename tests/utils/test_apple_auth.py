import datetime

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

import utils.apple_auth as apple_auth
from domain.models.auth_errors import ExternalAuthUnavailableError, InvalidExternalTokenError

BUNDLE_ID = "com.watchbox.watchbox"
RAW_NONCE = "nonce-brut-genere-par-l-app"

_private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)


class _SigningKey:
    key = _private_key.public_key()


@pytest.fixture(autouse=True)
def apple_config(monkeypatch):
    monkeypatch.setenv("APPLE_CLIENT_IDS", BUNDLE_ID)
    # Pas d'appel réseau : la « clé publique d'Apple » est celle générée ci-dessus
    monkeypatch.setattr(apple_auth._jwks_client, "get_signing_key_from_jwt", lambda token: _SigningKey())


def make_token(key=_private_key, **overrides):
    now = datetime.datetime.now(datetime.timezone.utc)
    claims = {
        "iss": "https://appleid.apple.com",
        "aud": BUNDLE_ID,
        "sub": "001234.apple-user",
        "email": "abc@privaterelay.appleid.com",
        "email_verified": "true",
        "nonce": apple_auth.hash_nonce(RAW_NONCE),
        "iat": now,
        "exp": now + datetime.timedelta(minutes=5),
        **overrides,
    }
    return jwt.encode(claims, key, algorithm="RS256", headers={"kid": "test"})


def test_valid_token_returns_claims():
    claims = apple_auth.verify_apple_identity_token(make_token(), RAW_NONCE)

    assert claims["sub"] == "001234.apple-user"
    assert apple_auth.is_apple_email_verified(claims)


@pytest.mark.parametrize("overrides", [
    {"aud": "com.autre.app"},
    {"iss": "https://faux-apple.example"},
    {"nonce": apple_auth.hash_nonce("autre-nonce")},
    {"exp": datetime.datetime(2020, 1, 1, tzinfo=datetime.timezone.utc)},
])
def test_invalid_claims_are_refused(overrides):
    with pytest.raises(InvalidExternalTokenError):
        apple_auth.verify_apple_identity_token(make_token(**overrides), RAW_NONCE)


def test_token_signed_with_another_key_is_refused():
    other_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    with pytest.raises(InvalidExternalTokenError):
        apple_auth.verify_apple_identity_token(make_token(key=other_key), RAW_NONCE)


def test_missing_nonce_is_refused():
    with pytest.raises(InvalidExternalTokenError):
        apple_auth.verify_apple_identity_token(make_token(), "")


def test_missing_configuration_is_reported(monkeypatch):
    monkeypatch.setenv("APPLE_CLIENT_IDS", "")

    with pytest.raises(ExternalAuthUnavailableError):
        apple_auth.verify_apple_identity_token(make_token(), RAW_NONCE)


def test_apple_keys_unreachable_is_reported(monkeypatch):
    def unreachable(token):
        raise jwt.PyJWKClientConnectionError("timeout")

    monkeypatch.setattr(apple_auth._jwks_client, "get_signing_key_from_jwt", unreachable)

    with pytest.raises(ExternalAuthUnavailableError):
        apple_auth.verify_apple_identity_token(make_token(), RAW_NONCE)


# ---------- Échange du code et révocation ----------

from cryptography.hazmat.primitives import serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ec  # noqa: E402

_p8_key = ec.generate_private_key(ec.SECP256R1())
_p8_pem = _p8_key.private_bytes(
    serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
).decode()


@pytest.fixture
def token_api(monkeypatch):
    monkeypatch.setenv("APPLE_TEAM_ID", "TEAM123456")
    monkeypatch.setenv("APPLE_KEY_ID", "KEY1234567")
    # Comme dans le .env : contenu du .p8 sur une ligne, retours à la ligne écrits \n
    monkeypatch.setenv("APPLE_PRIVATE_KEY", _p8_pem.replace("\n", "\\n"))
    calls = []

    class FakeResponse:
        def __init__(self, status_code, payload=None):
            self.status_code, self._payload, self.text = status_code, payload or {}, ""

        def json(self):
            return self._payload

    def fake_post(url, data, timeout):
        calls.append((url, data))
        return calls_response[0]

    calls_response = [FakeResponse(200, {"refresh_token": "apple-refresh"})]
    monkeypatch.setattr(apple_auth.requests, "post", fake_post)
    return calls, calls_response, FakeResponse


def test_client_secret_is_signed_with_the_p8_key(token_api):
    config = apple_auth._token_api_config()
    secret = apple_auth.create_client_secret(config)

    claims = jwt.decode(secret, _p8_key.public_key(), algorithms=["ES256"], audience="https://appleid.apple.com")
    assert claims["iss"] == "TEAM123456" and claims["sub"] == BUNDLE_ID
    assert jwt.get_unverified_header(secret)["kid"] == "KEY1234567"


def test_authorization_code_is_exchanged_for_a_refresh_token(token_api):
    calls, _, _ = token_api

    assert apple_auth.exchange_authorization_code("code-123") == "apple-refresh"
    url, data = calls[0]
    assert url == apple_auth.APPLE_TOKEN_URL
    assert data["code"] == "code-123" and data["grant_type"] == "authorization_code"
    assert data["client_id"] == BUNDLE_ID


def test_failed_exchange_returns_none(token_api):
    _, response, FakeResponse = token_api
    response[0] = FakeResponse(400, {"error": "invalid_grant"})

    assert apple_auth.exchange_authorization_code("code-expire") is None


def test_exchange_without_p8_configuration_returns_none(monkeypatch):
    monkeypatch.delenv("APPLE_PRIVATE_KEY", raising=False)

    assert apple_auth.exchange_authorization_code("code-123") is None


def test_refresh_token_is_revoked(token_api):
    calls, response, FakeResponse = token_api
    response[0] = FakeResponse(200)

    assert apple_auth.revoke_refresh_token("apple-refresh") is True
    url, data = calls[0]
    assert url == apple_auth.APPLE_REVOKE_URL
    assert data["token"] == "apple-refresh" and data["token_type_hint"] == "refresh_token"


def test_refused_revocation_returns_false(token_api):
    _, response, FakeResponse = token_api
    response[0] = FakeResponse(400)

    assert apple_auth.revoke_refresh_token("apple-refresh") is False
