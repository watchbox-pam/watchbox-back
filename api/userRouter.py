from typing import Optional, Annotated

from fastapi import APIRouter
from fastapi.params import Depends, Form
from starlette.exceptions import HTTPException
from pydantic import BaseModel
import uuid

from api.auth.verify_auth_token import check_jwt_token
from domain.interfaces.repositories.i_user_repository import IUserRepository
from domain.interfaces.services.i_user_service import IUserService
from domain.models.authErrors import (
    AccountConflictError,
    ExternalAuthUnavailableError,
    InvalidExternalTokenError,
    InvalidRegistrationTokenError,
)
from domain.models.googleRegistration import GoogleRegistration
from domain.models.profile_update_request import ProfileForm, ProfileFiles
from domain.models.userLogin import UserLogin
from domain.models.userPassword import UserPassword
from domain.models.userSignup import UserSignup
from domain.models.userVerification import UserVerification
from repository.playlist_repository import PlaylistRepository
from repository.user_repository import UserRepository
from service.user_service import UserService

user_router = APIRouter(prefix="/users", tags=["Users"])


def get_user_service() -> IUserService:
    repository: IUserRepository = UserRepository()  # Implémentation concrète
    playlist_repository = PlaylistRepository()  # Implémentation concrète de IPlaylistRepository
    return UserService(repository, playlist_repository)


@user_router.post("/signup")
async def create_user(user: UserSignup, service: IUserService = Depends(get_user_service)):
    try:
        user_id = service.create_user(user)
        if user_id:
            return user_id
        else:
            raise HTTPException(status_code=400, detail="L'inscription a échoué")
    except Exception as error:
        raise HTTPException(status_code=400, detail=str(error))


@user_router.post("/login")
async def login_user(user: UserLogin, service: IUserService = Depends(get_user_service)):
    try:
        result = service.login_user(user)
        if result:
            return result
        else:
            raise HTTPException(status_code=400, detail="La connexion a échoué")
    except Exception as error:
        raise HTTPException(status_code=400, detail=str(error))


class GoogleLoginRequest(BaseModel):
    id_token: str


@user_router.post("/auth/google")
def login_with_google(request: GoogleLoginRequest, service: IUserService = Depends(get_user_service)):
    """
    Connexion avec Google. Réponses possibles :
    - {"status": "logged_in", "user_id", "token", "username"} : même contenu que /users/login
    - {"status": "registration_required", "registration_token", "email", "suggested_username"} :
      l'app doit afficher le formulaire de fin d'inscription puis appeler /users/auth/google/register
    """
    try:
        return service.login_with_google(request.id_token)
    except InvalidExternalTokenError as error:
        print(f"[GOOGLE AUTH] {error}")
        raise HTTPException(status_code=401, detail="Connexion Google invalide, veuillez réessayer")
    except ExternalAuthUnavailableError as error:
        print(f"[GOOGLE AUTH] {error}")
        raise HTTPException(status_code=503, detail="La connexion avec Google est momentanément indisponible, réessayez dans quelques instants")
    except Exception as error:
        raise HTTPException(status_code=400, detail=str(error))


@user_router.post("/auth/google/register")
def register_with_google(registration: GoogleRegistration, service: IUserService = Depends(get_user_service)):
    """Fin de l'inscription avec Google : pseudo, date de naissance et pays. Renvoie le même contenu que /users/login."""
    try:
        return service.register_with_google(registration)
    except InvalidRegistrationTokenError as error:
        raise HTTPException(status_code=401, detail=str(error))
    except AccountConflictError as error:
        raise HTTPException(status_code=409, detail=str(error))
    except Exception as error:
        raise HTTPException(status_code=400, detail=str(error))


class AppleLoginRequest(BaseModel):
    identity_token: str
    # Nonce brut généré par l'app (Apple a reçu son SHA-256)
    nonce: str
    # Prénom fourni par Apple à l'app, uniquement à la première connexion
    given_name: Optional[str] = None
    # Code à usage unique (5 min), échangé contre un refresh token pour révoquer le lien à la suppression du compte
    authorization_code: Optional[str] = None


@user_router.post("/auth/apple")
def login_with_apple(request: AppleLoginRequest, service: IUserService = Depends(get_user_service)):
    """
    Connexion avec Apple (iOS). Mêmes réponses que /users/auth/google :
    - {"status": "logged_in", ...} ou {"status": "registration_required", ...}
      puis l'app appelle /users/auth/apple/register
    """
    try:
        return service.login_with_apple(request.identity_token, request.nonce, request.given_name,
                                        request.authorization_code)
    except InvalidExternalTokenError as error:
        print(f"[APPLE AUTH] {error}")
        raise HTTPException(status_code=401, detail="Connexion Apple invalide, veuillez réessayer")
    except ExternalAuthUnavailableError as error:
        print(f"[APPLE AUTH] {error}")
        raise HTTPException(status_code=503, detail="La connexion avec Apple est momentanément indisponible, réessayez dans quelques instants")
    except Exception as error:
        raise HTTPException(status_code=400, detail=str(error))


@user_router.post("/auth/apple/register")
def register_with_apple(registration: GoogleRegistration, service: IUserService = Depends(get_user_service)):
    """Fin de l'inscription avec Apple : mêmes données et réponses que /users/auth/google/register."""
    try:
        return service.register_with_apple(registration)
    except InvalidRegistrationTokenError as error:
        raise HTTPException(status_code=401, detail=str(error))
    except AccountConflictError as error:
        raise HTTPException(status_code=409, detail=str(error))
    except Exception as error:
        raise HTTPException(status_code=400, detail=str(error))


@user_router.get("/profile/{user_id}")
async def get_user_profile(user_id: str,
                            current_user_id: str = Depends(check_jwt_token),
                           service: IUserService = Depends(get_user_service)):
    try:
        id_str: str = str(user_id)
        user_profile = service.get_user_profile(id_str, current_user_id)
        if user_profile:
            return user_profile
        else:
            raise HTTPException(status_code=404, detail="Utilisateur non trouvé")
    except HTTPException as error:
        print(f"error 2 is {error}")
        raise
    except Exception as error:
        print(f"error 3 is {error}")
        raise HTTPException(status_code=400, detail=str(error))

@user_router.get("/profile/edit")
async def get_user_edit_info(current_user_id: str = Depends(check_jwt_token),
                              service: IUserService = Depends(get_user_service)):
    pass

@user_router.patch("/profile/edit")
async def update_user_profile(data: Annotated[ProfileForm, Form()],
                              files: Annotated[ProfileFiles, Depends()],
                              current_user_id: str = Depends(check_jwt_token),
                              service: IUserService = Depends(get_user_service)):
    pass

@user_router.post("/verification")
async def verify_user(user_verification: UserVerification, service: IUserService = Depends(get_user_service)):
    try:
        if user_verification.code == "" or user_verification.token == "":
            return False
        verification_result = service.verify_user(user_verification)

        if verification_result:
            return verification_result
        else:
            raise HTTPException(status_code=400, detail="La vérification a échoué")

    except Exception as error:
        raise HTTPException(status_code=400, detail=str(error))


@user_router.delete("")
async def delete_user(
    user_id: str = Depends(check_jwt_token),
    service: IUserService = Depends(get_user_service)
):

    try:
        id_str: str = str(user_id)
        success = service.delete_user(id_str)

        if success:
            return {
                "message": "Compte supprimé avec succès",
                "deleted_user_id": id_str
            }
        else:
            raise HTTPException(
                status_code=400,
                detail="La suppression a échoué"
            )

    except HTTPException:
        raise
    except Exception as error:
        raise HTTPException(
            status_code=400,
            detail=str(error)
        )

class UpdateSettingsRequest(BaseModel):
    adult_content: bool
    is_private: bool
    history_private: bool

@user_router.patch("/settings")
async def update_settings(
    request: UpdateSettingsRequest,
    user_id: str = Depends(check_jwt_token),
    service: IUserService = Depends(get_user_service)
):
    success = service.update_settings(user_id, request.adult_content, request.is_private, request.history_private)
    if not success:
        raise HTTPException(status_code=400, detail="Mise à jour des paramètres échouée")
    return {"success": True}


class ForgotPasswordRequest(BaseModel):
    email: str

@user_router.post("/forgot-password")
async def forgot_password(request: ForgotPasswordRequest, service: IUserService = Depends(get_user_service)):
    try:
        result = service.send_password_reset_email(request.email)
        return result
    except Exception as error:
        raise HTTPException(status_code=400, detail=str(error))


class CheckPasswordResetTokenRequest(BaseModel):
    token: str

@user_router.post("/check-password-reset-token")
async def forgot_password(request: CheckPasswordResetTokenRequest, service: IUserService = Depends(get_user_service)):
    try:
        result = service.check_password_reset_token(request.token)
        return result
    except Exception as error:
        raise HTTPException(status_code=400, detail=str(error))


@user_router.post("/reset-password")
async def reset_password(new_password: UserPassword, service: IUserService = Depends(get_user_service)):
    try:
        result = service.reset_user_password(new_password)
        return result
    except Exception as error:
        raise HTTPException(status_code=400, detail=str(error))


@user_router.get("/password_reset_token")
async def get_reset_password_token(user_id: str = Depends(check_jwt_token), service: IUserService = Depends(get_user_service)):
    try:
        result = service.get_password_reset_token(user_id)
        return result
    except Exception as error:
        raise HTTPException(status_code=400, detail=str(error))


class UserIdToFollow(BaseModel):
    userId: str

@user_router.post("/follow")
async def follow_user(user_id_to_follow: UserIdToFollow,
                      current_user_id: str = Depends(check_jwt_token),
                      service: IUserService = Depends(get_user_service)):
    try:
        result = service.follow_user(current_user_id, user_id_to_follow.userId)
        if not result:
            raise Exception("An error occured while following the user")
        return result
    except HTTPException as error:
        raise error
    except Exception as error:
        raise HTTPException(status_code=400, detail=str(error))


@user_router.get("/{user_id}/relations")
async def get_user_relations(
        user_id: str,
        current_user_id: str = Depends(check_jwt_token),
        service: IUserService = Depends(get_user_service)
):
    try:
        return service.get_user_relations(user_id, current_user_id)
    except HTTPException as error:
        print(error)
        raise error
    except Exception as error:
        print(error)
        raise HTTPException(status_code=400, detail=str(error))