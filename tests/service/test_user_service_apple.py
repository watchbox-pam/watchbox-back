import datetime
import uuid
from types import SimpleNamespace

import pytest

import service.user_service as user_service_module
from domain.models.auth_errors import AccountConflictError, InvalidRegistrationTokenError
from domain.models.google_registration import GoogleRegistration
from service.user_service import UserService
from utils.registration_token import create_registration_token


@pytest.fixture(autouse=True)
def jwt_config(monkeypatch):
    # Pas de dépendance au .env dans la CI
    monkeypatch.setenv("JWT_SECRET_KEY", "secret-de-test-suffisamment-long-pour-hs256")
    monkeypatch.setenv("JWT_ALGORITHM", "HS256")
    monkeypatch.setattr(user_service_module, "create_jwt_token", lambda payload: f"jwt-{payload['user_id']}")


class FakeUserRepository:
    def __init__(self):
        self.users = {}
        self.identities = {}
        self.refresh_tokens = {}

    def add_user(self, username, email, is_verified=True):
        user = SimpleNamespace(id=uuid.uuid4(), username=username, email=email,
                               is_verified=is_verified, password="hash", salt="s" * 32)
        self.users[str(user.id)] = user
        return user

    def get_user_by_provider_identity(self, provider, provider_user_id):
        return self.users.get(self.identities.get((provider, provider_user_id)))

    def get_user_by_email_insensitive(self, email):
        return next((u for u in self.users.values() if u.email.lower() == email.lower()), None)

    def get_user_by_username(self, username):
        return next((u for u in self.users.values() if u.username == username), None)

    def get_user_by_id(self, user_id):
        return self.users.get(str(user_id))

    def country_exists(self, iso):
        return iso == "FR"

    def create_external_user(self, user_id, username, email, birthdate, country, provider, provider_user_id, password_reset_token,
                             provider_refresh_token=None):
        self.users[user_id] = SimpleNamespace(id=uuid.UUID(user_id), username=username, email=email, is_verified=True,
                                              password=None, salt=None, birthdate=birthdate, country=country)
        self.identities[(provider, provider_user_id)] = user_id
        self.refresh_tokens[(provider, provider_user_id)] = provider_refresh_token
        return True

    def link_identity(self, user_id, provider, provider_user_id, secure_unverified_account, refresh_token=None):
        self.identities[(provider, provider_user_id)] = user_id
        self.refresh_tokens[(provider, provider_user_id)] = refresh_token
        if secure_unverified_account:
            user = self.users[user_id]
            user.is_verified, user.password, user.salt = True, None, None
        return True

    def update_last_connection(self, user_id):
        pass

    def save_identity_refresh_token(self, provider, provider_user_id, refresh_token):
        self.refresh_tokens[(provider, provider_user_id)] = refresh_token

    def get_identity_refresh_token(self, user_id, provider):
        return next((token for (p, sub), token in self.refresh_tokens.items()
                     if p == provider and self.identities.get((p, sub)) == user_id), None)

    def delete_user(self, user_id):
        return self.users.pop(user_id, None) is not None


class FakePlaylistRepository:
    def __init__(self):
        self.created_for = []

    def create_playlist_on_register(self, user_id):
        self.created_for.append(user_id)


APPLE_CLAIMS = {"sub": "001234.apple-user", "email": "abc@privaterelay.appleid.com", "email_verified": "true"}


def make_service(**claims):
    claims = {**APPLE_CLAIMS, **claims}
    repository, playlists = FakeUserRepository(), FakePlaylistRepository()
    received = {"codes": [], "revoked": []}

    def apple_verifier(token, nonce):
        received["nonce"] = nonce
        return claims

    def code_exchanger(code):
        received["codes"].append(code)
        return f"refresh-{code}"

    def token_revoker(token):
        received["revoked"].append(token)
        return received.get("revoke_result", True)

    service = UserService(repository, playlists, apple_token_verifier=apple_verifier,
                          apple_code_exchanger=code_exchanger, apple_token_revoker=token_revoker)
    return service, repository, playlists, received


def registration(token, username="Arno"):
    return GoogleRegistration(registration_token=token, username=username, birthdate=datetime.date(1995, 5, 20), country="FR")


def test_first_apple_login_asks_to_finish_registration_with_the_given_name():
    service, repository, _, received = make_service()

    result = service.login_with_apple("identity-token", "nonce-brut", given_name="Arnaud")

    assert received["nonce"] == "nonce-brut"
    assert result["status"] == "registration_required"
    assert result["email"] == "abc@privaterelay.appleid.com"
    assert result["suggested_username"] == "Arnaud"
    assert repository.users == {}


def test_registration_creates_the_account_then_apple_login_logs_in_even_without_email():
    service, repository, playlists, _ = make_service()
    token = service.login_with_apple("identity-token", "nonce")["registration_token"]

    created = service.register_with_apple(registration(token))

    assert created["status"] == "logged_in"
    assert repository.users[created["user_id"]].password is None
    assert playlists.created_for == [created["user_id"]]

    # Connexions suivantes : Apple peut ne plus transmettre l'adresse, le compte est retrouvé par son identifiant
    service.apple_token_verifier = lambda token, nonce: {"sub": APPLE_CLAIMS["sub"]}
    again = service.login_with_apple("identity-token", "nonce")
    assert again["status"] == "logged_in" and again["user_id"] == created["user_id"]


def test_existing_account_with_the_same_email_is_linked():
    service, repository, _, _ = make_service(email="arno@icloud.com")
    existing = repository.add_user("arno", "Arno@iCloud.com")

    result = service.login_with_apple("identity-token", "nonce")

    assert result["status"] == "logged_in" and result["user_id"] == str(existing.id)
    assert repository.identities[("apple", APPLE_CLAIMS["sub"])] == str(existing.id)


def test_unknown_account_without_email_is_refused():
    service, _, _, _ = make_service(email=None)

    with pytest.raises(Exception, match="adresse mail"):
        service.login_with_apple("identity-token", "nonce")


def test_unverified_apple_email_is_refused():
    service, _, _, _ = make_service(email_verified="false")

    with pytest.raises(Exception, match="pas vérifiée"):
        service.login_with_apple("identity-token", "nonce")


def test_a_google_registration_token_cannot_create_an_apple_account():
    service, _, _, _ = make_service()
    google_token = create_registration_token("google", "google-1", "arno@gmail.com")

    with pytest.raises(InvalidRegistrationTokenError):
        service.register_with_apple(registration(google_token))


def test_authorization_code_is_exchanged_and_kept_until_the_account_is_created():
    service, repository, _, received = make_service()

    token = service.login_with_apple("identity-token", "nonce", authorization_code="code-1")["registration_token"]
    created = service.register_with_apple(registration(token))

    assert received["codes"] == ["code-1"]
    assert repository.refresh_tokens[("apple", APPLE_CLAIMS["sub"])] == "refresh-code-1"
    assert repository.get_identity_refresh_token(created["user_id"], "apple") == "refresh-code-1"


def test_known_account_gets_the_latest_refresh_token():
    service, repository, _, _ = make_service()
    token = service.login_with_apple("identity-token", "nonce", authorization_code="code-1")["registration_token"]
    service.register_with_apple(registration(token))

    service.login_with_apple("identity-token", "nonce", authorization_code="code-2")

    assert repository.refresh_tokens[("apple", APPLE_CLAIMS["sub"])] == "refresh-code-2"


def test_login_without_code_does_not_call_apple():
    service, _, _, received = make_service()

    service.login_with_apple("identity-token", "nonce")

    assert received["codes"] == []


def test_deleting_the_account_revokes_the_apple_link():
    service, repository, _, received = make_service()
    token = service.login_with_apple("identity-token", "nonce", authorization_code="code-1")["registration_token"]
    created = service.register_with_apple(registration(token))

    assert service.delete_user(created["user_id"]) is True

    assert received["revoked"] == ["refresh-code-1"]
    assert created["user_id"] not in repository.users


def test_account_is_deleted_even_if_apple_refuses_the_revocation():
    service, repository, _, received = make_service()
    token = service.login_with_apple("identity-token", "nonce", authorization_code="code-1")["registration_token"]
    created = service.register_with_apple(registration(token))
    received["revoke_result"] = False

    assert service.delete_user(created["user_id"]) is True
    assert created["user_id"] not in repository.users
