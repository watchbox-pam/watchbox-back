import jwt
import pytest

from utils.registration_token import create_registration_token, read_registration_token


@pytest.fixture(autouse=True)
def jwt_config(monkeypatch):
    monkeypatch.setenv("JWT_SECRET_KEY", "secret-de-test-suffisamment-long-pour-hs256")
    monkeypatch.setenv("JWT_ALGORITHM", "HS256")


def test_refresh_token_travels_encrypted():
    token = create_registration_token("apple", "001234.apple-user", "abc@privaterelay.appleid.com", "apple-refresh")

    # Lisible par l'app (signé, pas chiffré) : le refresh token ne doit pas y apparaître en clair
    payload = jwt.decode(token, options={"verify_signature": False})
    assert "apple-refresh" not in str(payload)

    assert read_registration_token(token)["refresh_token"] == "apple-refresh"


def test_registration_token_without_refresh_token():
    token = create_registration_token("google", "google-1", "arno@gmail.com")

    data = read_registration_token(token)
    assert data == {"provider": "google", "sub": "google-1", "email": "arno@gmail.com", "refresh_token": None}
