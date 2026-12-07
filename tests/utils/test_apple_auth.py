import datetime

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

import utils.apple_auth as apple_auth
from domain.models.authErrors import ExternalAuthUnavailableError, InvalidExternalTokenError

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
