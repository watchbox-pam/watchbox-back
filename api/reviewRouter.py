from dataclasses import replace
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, status
from fastapi.params import Depends
from pydantic import BaseModel
from starlette.exceptions import HTTPException

from api.auth.verify_auth_token import check_jwt_token
from domain.interfaces.repositories.i_playlist_repository import IPlaylistRepository
from domain.interfaces.repositories.i_review_repository import IReviewRepository
from domain.interfaces.services.i_review_service import IReviewService
from domain.models.review import Review
from repository.playlist_repository import PlaylistRepository
from repository.review_repository import ReviewRepository
from service.review_service import ReviewService
from service.training_service import TrainingService
from domain.interfaces.repositories.i_recommendation_repository import IRecommendationRepository
from repository.recommentation_repository import RecommendationRepository

review_router = APIRouter(prefix="/reviews", tags=["Reviews"])

TRAINING_THRESHOLD = 50

def get_review_service() -> IReviewService:
    repository: IReviewRepository = ReviewRepository()
    playlist_repository: IPlaylistRepository = PlaylistRepository()
    return ReviewService(repository, playlist_repository)

def get_review_repository() -> ReviewRepository:
    return ReviewRepository()

@review_router.post("")
async def create_review(
    review: Review,
    background_tasks: BackgroundTasks,
    user_id: str = Depends(check_jwt_token),
    service: IReviewService = Depends(get_review_service),
    repo: ReviewRepository = Depends(get_review_repository)
):
    try:
        is_new_rating = service.create_review(replace(review, userId=user_id))
        # Le modèle de recommandation n'apprend que des notes de films
        if is_new_rating and review.movieId is not None:
            new_count = repo.increment_counter()
            if new_count >= TRAINING_THRESHOLD:
                repo.reset_counter()
                background_tasks.add_task(
                    TrainingService(RecommendationRepository(), PlaylistRepository()).build_and_train
                )
                print(f"Réentraînement déclenché en arrière-plan après {TRAINING_THRESHOLD} nouveaux ratings")
        return True
    except Exception as error:
        raise HTTPException(status_code=400, detail=str(error))

# def (et non async def) : le repository est synchrone, FastAPI l'exécute dans son threadpool
@review_router.get("/movie/{movie_id}")
def get_reviews(
    movie_id: int,
    user_id: str = Depends(check_jwt_token),
    service: IReviewService = Depends(get_review_service)
):
    try:
        reviews = service.get_reviews_by_media(movie_id, user_id)
        return reviews
    except Exception as error:
        raise HTTPException(status_code=400, detail=str(error))

@review_router.get("/movie/{movie_id}/me")
def get_my_rating(
    movie_id: int,
    user_id: str = Depends(check_jwt_token),
    service: IReviewService = Depends(get_review_service)
):
    """Note (sur 10) de l'utilisateur connecté pour ce film : {"rating": int | None}."""
    try:
        return {"rating": service.get_user_rating(movie_id, user_id)}
    except Exception as error:
        raise HTTPException(status_code=400, detail=str(error))

# Série : /tv/{id} ; saison : ?season=N ; épisode : ?season=N&episode=M
@review_router.get("/tv/{tv_id}")
def get_tv_reviews(
    tv_id: int,
    season: int | None = None,
    episode: int | None = None,
    user_id: str = Depends(check_jwt_token),
    service: IReviewService = Depends(get_review_service)
):
    if episode is not None and season is None:
        raise HTTPException(status_code=400, detail="Épisode sans saison")
    try:
        return service.get_reviews_by_tv(tv_id, season, episode, user_id)
    except Exception as error:
        raise HTTPException(status_code=400, detail=str(error))

@review_router.get("/tv/{tv_id}/me")
def get_my_tv_rating(
    tv_id: int,
    season: int | None = None,
    episode: int | None = None,
    user_id: str = Depends(check_jwt_token),
    service: IReviewService = Depends(get_review_service)
):
    """Note (sur 10) de l'utilisateur connecté pour cette série / saison / épisode : {"rating": int | None}."""
    if episode is not None and season is None:
        raise HTTPException(status_code=400, detail="Épisode sans saison")
    try:
        return {"rating": service.get_user_tv_rating(tv_id, season, episode, user_id)}
    except Exception as error:
        raise HTTPException(status_code=400, detail=str(error))

@review_router.post("/{review_id}/like")
def toggle_like(
    review_id: int,
    user_id: str = Depends(check_jwt_token),
    service: IReviewService = Depends(get_review_service)
):
    """Like / unlike un commentaire. Renvoie {"liked": bool, "likes": int}."""
    try:
        return service.toggle_like(review_id, user_id)
    except LookupError as error:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(error))
    except Exception as error:
        raise HTTPException(status_code=400, detail=str(error))


@review_router.delete("/{review_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_review(
    review_id: int,
    user_id: str = Depends(check_jwt_token),
    service: IReviewService = Depends(get_review_service)
):
    """Supprime un commentaire de l'utilisateur connecté (et ses réponses)."""
    try:
        service.delete_review(review_id, user_id)
    except LookupError as error:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(error))
    except PermissionError as error:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(error))
    except Exception as error:
        raise HTTPException(status_code=400, detail=str(error))


class UpdateRequest(BaseModel):
    comment: str
    isSpoiler: bool = False


@review_router.patch("/{review_id}", status_code=status.HTTP_204_NO_CONTENT)
def update_review(
    review_id: int,
    body: UpdateRequest,
    user_id: str = Depends(check_jwt_token),
    service: IReviewService = Depends(get_review_service)
):
    """Modifie un commentaire de l'utilisateur connecté."""
    try:
        service.update_review(review_id, user_id, body.comment, body.isSpoiler)
    except LookupError as error:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(error))
    except PermissionError as error:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(error))
    except Exception as error:
        raise HTTPException(status_code=400, detail=str(error))


class ReportRequest(BaseModel):
    reason: Literal["spam", "harassment", "hate", "spoiler", "inappropriate", "other"]


@review_router.post("/{review_id}/report", status_code=status.HTTP_204_NO_CONTENT)
def report_review(
    review_id: int,
    body: ReportRequest,
    user_id: str = Depends(check_jwt_token),
    service: IReviewService = Depends(get_review_service)
):
    """Signale le commentaire d'un autre utilisateur ; il ne lui est plus affiché."""
    try:
        service.report_review(review_id, user_id, body.reason)
    except LookupError as error:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(error))
    except Exception as error:
        raise HTTPException(status_code=400, detail=str(error))
