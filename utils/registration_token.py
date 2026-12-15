import base64
import datetime
import os
from hashlib import sha256
from typing import Optional

import jwt
from cryptography.fernet import Fernet, InvalidToken
from dotenv import load_dotenv

from domain.models.auth_errors import InvalidRegistrationTokenError

load_dotenv()

REGISTRATION_TOKEN_PURPOSE = "external_registration"
REGISTRATION_TOKEN_MINUTES = 15


def _refresh_token_cipher() -> Fernet:
    """
    Le jeton d'inscription transite par l'app (il est seulement signé, pas chiffré) :
    le refresh token Apple qu'il transporte est donc chiffré, avec une clé dérivée de JWT_SECRET_KEY.
    """
    secret = os.getenv("JWT_SECRET_KEY", "")
    key = base64.urlsafe_b64encode(sha256(f"registration-refresh-token:{secret}".encode("utf-8")).digest())
    return Fernet(key)


def create_registration_token(provider: str, provider_user_id: str, email: str,
                              provider_refresh_token: Optional[str] = None) -> str:
    """
    Jeton temporaire remis à l'app quand un compte Google / Apple n'existe pas encore.
    Il prouve, pendant 15 minutes, que le backend a déjà vérifié l'identité de la personne.
    Il ne contient pas de "user_id" : il ne peut donc pas servir de jeton de session.
    """
    now = datetime.datetime.now(datetime.timezone.utc)
    payload = {
        "purpose": REGISTRATION_TOKEN_PURPOSE,
        "provider": provider,
        "sub": provider_user_id,
        "email": email,
        # Apple : refresh token obtenu à l'étape 1, enregistré à la création du compte (révocation)
        "prt": _refresh_token_cipher().encrypt(provider_refresh_token.encode("utf-8")).decode("ascii")
        if provider_refresh_token else None,
        "iat": now,
        "exp": now + datetime.timedelta(minutes=REGISTRATION_TOKEN_MINUTES),
    }
    return jwt.encode(payload, os.getenv("JWT_SECRET_KEY"), algorithm=os.getenv("JWT_ALGORITHM"))


def read_registration_token(token: str) -> dict:
    """
    :return: {"provider", "sub", "email", "refresh_token"}
    :raises InvalidRegistrationTokenError: jeton invalide, falsifié ou expiré
    """
    try:
        payload = jwt.decode(token, os.getenv("JWT_SECRET_KEY"), algorithms=[os.getenv("JWT_ALGORITHM")])
    except jwt.ExpiredSignatureError as error:
        raise InvalidRegistrationTokenError("L'inscription a expiré, veuillez recommencer") from error
    except jwt.PyJWTError as error:
        raise InvalidRegistrationTokenError("Jeton d'inscription invalide") from error

    if payload.get("purpose") != REGISTRATION_TOKEN_PURPOSE or not payload.get("sub") or not payload.get("email"):
        raise InvalidRegistrationTokenError("Jeton d'inscription invalide")

    refresh_token = None
    if payload.get("prt"):
        try:
            refresh_token = _refresh_token_cipher().decrypt(payload["prt"].encode("ascii")).decode("utf-8")
        except InvalidToken:
            # Clé changée entre-temps : le compte sera créé, sans possibilité de révocation chez Apple
            refresh_token = None

    return {"provider": payload.get("provider"), "sub": payload["sub"], "email": payload["email"],
            "refresh_token": refresh_token}
