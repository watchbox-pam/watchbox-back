import logging
import os
import time
from hashlib import sha256
from typing import Optional

import jwt
import requests
from dotenv import load_dotenv

from domain.models.auth_errors import ExternalAuthUnavailableError, InvalidExternalTokenError

load_dotenv()

logger = logging.getLogger(__name__)

APPLE_ISSUER = "https://appleid.apple.com"
APPLE_KEYS_URL = "https://appleid.apple.com/auth/keys"
APPLE_TOKEN_URL = "https://appleid.apple.com/auth/token"
APPLE_REVOKE_URL = "https://appleid.apple.com/auth/revoke"

# Délai max (secondes) des appels à l'API d'Apple (échange du code, révocation)
APPLE_API_TIMEOUT = 5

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


# ---------- API « Sign in with Apple » : échange du code et révocation ----------
# Apple impose de révoquer le lien avec l'app quand l'utilisateur supprime son compte.
# Il faut pour cela un refresh token, obtenu en échangeant l'authorization code fourni à l'app
# (valable 5 minutes, une seule fois). Ces appels demandent une clé « Sign in with Apple » (.p8).


def _token_api_config() -> Optional[dict]:
    """
    APPLE_TEAM_ID, APPLE_KEY_ID, APPLE_PRIVATE_KEY (contenu du fichier .p8, retours à la ligne
    écrits \\n possibles) et APPLE_CLIENT_IDS (le premier sert de client_id).
    :return: None si un élément manque
    """
    client_ids = _allowed_client_ids()
    team_id = os.getenv("APPLE_TEAM_ID", "").strip()
    key_id = os.getenv("APPLE_KEY_ID", "").strip()
    private_key = os.getenv("APPLE_PRIVATE_KEY", "").replace("\\n", "\n").strip()
    if not (client_ids and team_id and key_id and private_key):
        return None
    return {"client_id": client_ids[0], "team_id": team_id, "key_id": key_id, "private_key": private_key}


def create_client_secret(config: dict) -> str:
    """« Client secret » attendu par Apple : un JWT signé ES256 avec la clé .p8 (valable 5 minutes ici)."""
    now = int(time.time())
    return jwt.encode(
        {"iss": config["team_id"], "iat": now, "exp": now + 300, "aud": APPLE_ISSUER, "sub": config["client_id"]},
        config["private_key"],
        algorithm="ES256",
        headers={"kid": config["key_id"]},
    )


def exchange_authorization_code(authorization_code: str) -> Optional[str]:
    """
    Échange l'authorization code contre un refresh token, gardé pour la révocation.
    Meilleur effort : renvoie None (et le note dans les logs) si l'échange échoue, sans bloquer la connexion.
    """
    config = _token_api_config()
    if config is None:
        logger.warning("[APPLE AUTH] APPLE_TEAM_ID / APPLE_KEY_ID / APPLE_PRIVATE_KEY manquants : pas de refresh token")
        return None
    try:
        response = requests.post(APPLE_TOKEN_URL, data={
            "client_id": config["client_id"],
            "client_secret": create_client_secret(config),
            "code": authorization_code,
            "grant_type": "authorization_code",
        }, timeout=APPLE_API_TIMEOUT)
        if response.status_code != 200:
            logger.warning("[APPLE AUTH] Échange du code refusé (%s) : %s", response.status_code, response.text[:200])
            return None
        return response.json().get("refresh_token")
    except (requests.RequestException, ValueError, jwt.PyJWTError) as error:
        logger.warning("[APPLE AUTH] Échange du code impossible : %s", error)
        return None


def revoke_refresh_token(refresh_token: str) -> bool:
    """
    Révoque le lien entre le compte Apple et Watchbox (à la suppression du compte).
    :return: True si Apple a accepté la révocation
    """
    config = _token_api_config()
    if config is None:
        logger.warning("[APPLE AUTH] Configuration de l'API Apple manquante : révocation impossible")
        return False
    try:
        response = requests.post(APPLE_REVOKE_URL, data={
            "client_id": config["client_id"],
            "client_secret": create_client_secret(config),
            "token": refresh_token,
            "token_type_hint": "refresh_token",
        }, timeout=APPLE_API_TIMEOUT)
        if response.status_code != 200:
            logger.warning("[APPLE AUTH] Révocation refusée (%s) : %s", response.status_code, response.text[:200])
            return False
        return True
    except (requests.RequestException, jwt.PyJWTError) as error:
        logger.warning("[APPLE AUTH] Révocation impossible : %s", error)
        return False
