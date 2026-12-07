import os
from hashlib import sha256

import jwt
from dotenv import load_dotenv

from domain.models.authErrors import ExternalAuthUnavailableError, InvalidExternalTokenError

load_dotenv()

APPLE_ISSUER = "https://appleid.apple.com"
APPLE_KEYS_URL = "https://appleid.apple.com/auth/keys"

# Délai max (secondes) pour télécharger les clés publiques d'Apple
APPLE_KEYS_TIMEOUT = 5

# Clés publiques d'Apple, gardées en cache 1 h (Apple les change rarement)
_jwks_client = jwt.PyJWKClient(APPLE_KEYS_URL, cache_keys=True, lifespan=3600, timeout=APPLE_KEYS_TIMEOUT)


def _allowed_client_ids() -> list[str]:
    """
    APPLE_CLIENT_IDS : identifiants acceptés comme destinataire (aud) du jeton, séparés par des virgules.
    Avec « Se connecter avec Apple » dans l'app iOS, c'est l'identifiant de l'app (bundle ID).
    """
    raw = os.getenv("APPLE_CLIENT_IDS", "")
    return [client_id.strip() for client_id in raw.split(",") if client_id.strip()]


def hash_nonce(raw_nonce: str) -> str:
    """L'app envoie à Apple le SHA-256 du nonce, et au backend le nonce brut."""
    return sha256(raw_nonce.encode("utf-8")).hexdigest()


def verify_apple_identity_token(token: str, raw_nonce: str) -> dict:
    """
    Vérifie la signature, l'expiration, l'émetteur, l'audience et le nonce d'un identity token Apple.
    Le nonce empêche de rejouer un jeton intercepté : il doit correspondre à celui généré par l'app.
    :return: les informations du compte (sub, email, email_verified, is_private_email...)
    :raises InvalidExternalTokenError: jeton invalide
    :raises ExternalAuthUnavailableError: configuration manquante ou Apple injoignable
    """
    client_ids = _allowed_client_ids()
    if not client_ids:
        raise ExternalAuthUnavailableError("Configuration APPLE_CLIENT_IDS manquante")

    if not raw_nonce:
        raise InvalidExternalTokenError("Nonce manquant")

    try:
        signing_key = _jwks_client.get_signing_key_from_jwt(token)
    except jwt.PyJWKClientConnectionError as error:
        raise ExternalAuthUnavailableError(f"Clés publiques Apple injoignables : {error}") from error
    except (jwt.PyJWKClientError, jwt.PyJWTError) as error:
        # Jeton illisible ou signé avec une clé inconnue d'Apple
        raise InvalidExternalTokenError(f"Jeton Apple invalide : {error}") from error

    try:
        claims: dict = jwt.decode(
            token,
            signing_key.key,
            algorithms=["RS256"],
            audience=client_ids,
            issuer=APPLE_ISSUER,
            options={"require": ["exp", "iat", "iss", "aud", "sub"]},
        )
    except jwt.InvalidAudienceError as error:
        raise InvalidExternalTokenError("Ce jeton Apple n'a pas été émis pour Watchbox") from error
    except jwt.PyJWTError as error:
        # Signature, expiration, émetteur ou format invalide
        raise InvalidExternalTokenError(f"Jeton Apple invalide : {error}") from error

    if claims.get("nonce") != hash_nonce(raw_nonce):
        raise InvalidExternalTokenError("Nonce du jeton Apple invalide")

    return claims


def is_apple_email_verified(claims: dict) -> bool:
    # Apple renvoie selon les cas un booléen ou la chaîne "true"
    value = claims.get("email_verified")
    return value is True or value == "true"
