from fastapi import APIRouter, Query
from fastapi.params import Depends

from api.auth.verify_auth_token import check_jwt_token, get_adult_content
from domain.interfaces.repositories.i_playlist_repository import IPlaylistRepository
from domain.interfaces.repositories.i_recommendation_repository import IRecommendationRepository
from domain.interfaces.services.i_recommendation_service import IRecommendationService
from domain.models.emotion import Emotion
from repository.playlist_repository import PlaylistRepository
from repository.recommendation_repository import RecommendationRepository
from service.recommendation_service import RecommendationService
from domain.models.home_theme import HomeTheme
from repository.taste_profile_repository import TasteProfileRepository
from service.home_themes_service import HomeThemesService
from service.home_series_themes_service import HomeSeriesThemesService
from repository.tv_catalogue_repository import TvCatalogueRepository
from service.series_recommendation_service import SeriesRecommendationService
from service.taste_profile_service import TasteProfileService

recommendation_router = APIRouter(prefix="/recommendations", tags=["Recommendations"])

def get_recommendation_service() -> IRecommendationService:
    repository: IRecommendationRepository = RecommendationRepository()
    playlist_repository: IPlaylistRepository = PlaylistRepository()
    return RecommendationService(repository, playlist_repository)

def get_current_user(user_id: str = Depends(check_jwt_token)):
    return user_id

@recommendation_router.get("/because-you-liked")
def get_because_you_liked(
    user_id: str = Depends(get_current_user),
    include_adult: bool = Depends(get_adult_content),
    service: IRecommendationService = Depends(get_recommendation_service),
    limit: int = Query(20, ge=1, le=50)
):
    return service.get_because_you_liked(user_id, limit=limit, include_adult=include_adult)

def get_home_themes_service() -> HomeThemesService:
    recommendation_repository = RecommendationRepository()
    taste_repository = TasteProfileRepository()
    return HomeThemesService(TasteProfileService(taste_repository, recommendation_repository),
                             taste_repository, recommendation_repository)

# Déclarée avant /home pour la lisibilité ; chemins distincts, pas de conflit
@recommendation_router.get("/home/themes", response_model=list[HomeTheme])
def get_home_themes(
    user_id: str = Depends(get_current_user),
    include_adult: bool = Depends(get_adult_content),
    service: HomeThemesService = Depends(get_home_themes_service),
    limit: int = Query(15, ge=5, le=30)
):
    return service.get_themes(user_id, limit=limit, include_adult=include_adult)

def get_home_series_themes_service() -> HomeSeriesThemesService:
    return HomeSeriesThemesService(TvCatalogueRepository(), TasteProfileRepository())

@recommendation_router.get("/home/series-themes", response_model=list[HomeTheme])
def get_home_series_themes(
    user_id: str = Depends(get_current_user),
    include_adult: bool = Depends(get_adult_content),
    service: HomeSeriesThemesService = Depends(get_home_series_themes_service),
    limit: int = Query(15, ge=5, le=30)
):
    return service.get_themes(user_id, limit=limit, include_adult=include_adult)

@recommendation_router.get("/home")
def get_home_recommendations(
    user_id: str = Depends(get_current_user),
    include_adult: bool = Depends(get_adult_content),
    service: IRecommendationService = Depends(get_recommendation_service),
    limit: int = Query(20, ge=1, le=50)
):
    return service.get_recommendations(None, user_id, limit=limit, include_adult=include_adult)

def _parse_ids(raw: str | None) -> list[int]:
    return [int(part.strip()) for part in (raw or "").split(",") if part.strip().isdigit()]

# Séries : déclarée avant /recommended/{emotion} pour la lisibilité ; chemins distincts
@recommendation_router.get("/series/recommended/{emotion}")
def get_recommended_series(
    emotion: Emotion,
    user_id: str = Depends(get_current_user),
    include_adult: bool = Depends(get_adult_content),
    limit: int = Query(10, ge=1, le=50),
    exclude_ids: str | None = Query(None)
):
    service = SeriesRecommendationService(TvCatalogueRepository())
    return service.get_recommendations(emotion, user_id, limit=limit, exclude_ids=_parse_ids(exclude_ids),
                                       include_adult=include_adult)

@recommendation_router.get("/recommended/{emotion}")
async def get_recommended_movies(
    emotion: Emotion,
    user_id: str = Depends(get_current_user),
    include_adult: bool = Depends(get_adult_content),
    service: IRecommendationService = Depends(get_recommendation_service),
    limit: int = Query(10, ge=1, le=50),
    exclude_ids: str | None = Query(None)
):
    exclude_list: list[int] = []
    if exclude_ids:
        for part in exclude_ids.split(","):
            part = part.strip()
            if part.isdigit():
                exclude_list.append(int(part))

    movies = service.get_recommendations(
        emotion,
        user_id,
        limit=limit,
        exclude_ids=exclude_list,
        include_adult=include_adult
    )
    return movies
