from typing import List

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field

from api.auth.verify_auth_token import check_jwt_token, get_adult_content
from domain.interfaces.services.i_onboarding_movie_service import IOnboardingMovieService
from domain.interfaces.services.i_user_provider_service import IUserProviderService
from domain.models.provider_errors import InvalidProviderError, ProviderCatalogUnavailableError
from repository.onboarding_movie_repository import OnboardingMovieRepository
from repository.provider_repository import ProviderRepository
from repository.user_provider_repository import UserProviderRepository
from service.onboarding_movie_service import OnboardingMovieService
from service.user_provider_service import UserProviderService
from repository.user_image_repository import UserImageRepository
from service.user_image_service import UserImageService
from utils.image_storage import MAX_UPLOAD_BYTES, ImageStorage, InvalidImageError

user_me_router = APIRouter(prefix="/users/me", tags=["Users"])

# Handlers en "def" (pas "async def") : services et repositories synchrones (SQLAlchemy, requests vers TMDB).
# FastAPI les exécute dans un threadpool, sans bloquer la boucle d'événements.


def get_user_provider_service() -> IUserProviderService:
    return UserProviderService(UserProviderRepository(), ProviderRepository())


def get_onboarding_movie_service() -> IOnboardingMovieService:
    return OnboardingMovieService(OnboardingMovieRepository(), UserProviderRepository())


class UpdateUserProvidersRequest(BaseModel):
    provider_ids: List[int] = Field(default_factory=list, max_length=100)


@user_me_router.get("/providers")
def get_my_providers(
    user_id: str = Depends(check_jwt_token),
    service: IUserProviderService = Depends(get_user_provider_service)
):
    """Plateformes de streaming de l'utilisateur connecté."""
    return service.get_user_providers(user_id)


@user_me_router.put("/providers")
def update_my_providers(
    request: UpdateUserProvidersRequest,
    user_id: str = Depends(check_jwt_token),
    service: IUserProviderService = Depends(get_user_provider_service)
):
    """Remplace toute la sélection (liste vide = aucune plateforme)."""
    try:
        return service.set_user_providers(user_id, request.provider_ids)
    except InvalidProviderError as error:
        raise HTTPException(status_code=400, detail=str(error))
    except ProviderCatalogUnavailableError:
        raise HTTPException(status_code=503, detail="Liste des plateformes indisponible, réessayez plus tard")


@user_me_router.get("/onboarding")
def get_my_onboarding(
    user_id: str = Depends(check_jwt_token),
    service: IUserProviderService = Depends(get_user_provider_service)
):
    completed_at = service.get_onboarding_completed_at(user_id)
    return {"onboarding_completed": completed_at is not None, "onboarding_completed_at": completed_at}


@user_me_router.post("/onboarding/complete")
def complete_my_onboarding(
    user_id: str = Depends(check_jwt_token),
    service: IUserProviderService = Depends(get_user_provider_service)
):
    """Appelé à la fin du swipe d'onboarding, ou quand l'utilisateur le passe."""
    completed_at = service.complete_onboarding(user_id)
    return {"onboarding_completed": completed_at is not None, "onboarding_completed_at": completed_at}


@user_me_router.get("/onboarding/movies")
def get_my_onboarding_movies(
    count: int = Query(default=15, ge=1, le=30),
    user_id: str = Depends(check_jwt_token),
    include_adult: bool = Depends(get_adult_content),
    service: IOnboardingMovieService = Depends(get_onboarding_movie_service)
):
    """
    Films à swiper pendant l'onboarding : populaires, variés en genres,
    en priorité disponibles sur les plateformes de l'utilisateur. Liste vide possible.
    """
    return service.get_onboarding_movies(user_id, count, include_adult)


# ------------------------------------------------------------ photo de profil et bannière
def get_user_image_service() -> UserImageService:
    return UserImageService(UserImageRepository(), ImageStorage())


def _read_upload(file: UploadFile) -> bytes:
    data = file.file.read(MAX_UPLOAD_BYTES + 1)   # on ne lit jamais plus que la limite
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="L'image est trop lourde (10 Mo maximum).")
    return data


def _upload(kind: str, file: UploadFile, user_id: str, service: UserImageService) -> dict:
    try:
        path = service.upload(user_id, kind, _read_upload(file))
    except InvalidImageError as error:
        raise HTTPException(status_code=400, detail=str(error))
    return {"path": path}


@user_me_router.put("/picture")
def upload_my_picture(
    file: UploadFile = File(...),
    user_id: str = Depends(check_jwt_token),
    service: UserImageService = Depends(get_user_image_service)
):
    """Photo de profil : recadrée en carré 400 x 400, WebP. Renvoie le chemin à préfixer par /media/."""
    return _upload("avatar", file, user_id, service)


@user_me_router.put("/banner")
def upload_my_banner(
    file: UploadFile = File(...),
    user_id: str = Depends(check_jwt_token),
    service: UserImageService = Depends(get_user_image_service)
):
    """Bannière : recadrée en 1500 x 500, WebP."""
    return _upload("banner", file, user_id, service)


@user_me_router.delete("/picture", status_code=204)
def delete_my_picture(user_id: str = Depends(check_jwt_token),
                      service: UserImageService = Depends(get_user_image_service)):
    service.remove(user_id, "avatar")


@user_me_router.delete("/banner", status_code=204)
def delete_my_banner(user_id: str = Depends(check_jwt_token),
                     service: UserImageService = Depends(get_user_image_service)):
    service.remove(user_id, "banner")
