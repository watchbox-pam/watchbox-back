from typing import Literal

from fastapi import APIRouter
from fastapi.params import Depends
from starlette.exceptions import HTTPException

from api.auth.verify_auth_token import check_jwt_token, get_adult_content
from domain.interfaces.repositories.i_tv_repository import ITvRepository
from domain.interfaces.services.i_tv_service import ITvService
from domain.interfaces.services.i_tv_watched_service import ITvWatchedService
from repository.tv_repository import TvRepository
from repository.tv_watched_repository import TvWatchedRepository
from service.tv_service import TvService
from service.tv_watched_service import TvWatchedService

tv_router = APIRouter(prefix="/tv", tags=["TV"])


def get_tv_service() -> ITvService:
    repository: ITvRepository = TvRepository()
    return TvService(repository)


def get_tv_watched_service() -> ITvWatchedService:
    return TvWatchedService(TvWatchedRepository(), TvRepository())


@tv_router.get("/id/{tv_id}")
async def get_tv_by_id(tv_id: int, include_adult: bool = Depends(get_adult_content), service: ITvService = Depends(get_tv_service)):
    """
        Returns the details for a TV series based on its id
        :param tv_id: the TMDB id of the series
        :param include_adult: whether adult content is included
        :param service: the service to call to get the info
        :return: the details of the series / or a 404 error if the id does not exist
        """
    series = service.find_by_id(tv_id, include_adult)
    if series:
        return series
    else:
        raise HTTPException(status_code=404, detail="Series not found")


@tv_router.get("/id/{tv_id}/season/{season_number}")
async def get_tv_season(tv_id: int, season_number: int, service: ITvService = Depends(get_tv_service)):
    """
        Returns the details of a season of a TV series, with its episodes
        :param tv_id: the TMDB id of the series
        :param season_number: the number of the season (0 = specials)
        :param service: the service to call to get the info
        :return: the details of the season / or a 404 error if it does not exist
        """
    season = service.find_season(tv_id, season_number)
    if season:
        return season
    else:
        raise HTTPException(status_code=404, detail="Season not found")


@tv_router.get("/id/{tv_id}/season/{season_number}/episode/{episode_number}")
async def get_tv_episode(tv_id: int, season_number: int, episode_number: int, service: ITvService = Depends(get_tv_service)):
    """
        Returns the details of an episode of a TV series
        :param tv_id: the TMDB id of the series
        :param season_number: the number of the season
        :param episode_number: the number of the episode in the season
        :param service: the service to call to get the info
        :return: the details of the episode / or a 404 error if it does not exist
        """
    episode = service.find_episode(tv_id, season_number, episode_number)
    if episode:
        return episode
    else:
        raise HTTPException(status_code=404, detail="Episode not found")


@tv_router.get("/popular/{time_window}")
async def get_tv_by_time_window(time_window: Literal["day", "week"], page: int = 1, include_adult: bool = Depends(get_adult_content), service: ITvService = Depends(get_tv_service)):
    """
        Returns the trending TV series for a time window
        :param time_window: "day" or "week"
        :param page: the TMDB results page
        :param include_adult: whether adult content is included
        :param service: the service to call to get the info
        :return: the popular series / or a 404 error if none were found
        """
    series = service.find_by_time_window(time_window, page, include_adult)
    if series:
        return series
    else:
        raise HTTPException(status_code=404, detail="Series not found")


@tv_router.get("/genres/{genre}")
async def get_tv_by_genre(genre: int, include_adult: bool = Depends(get_adult_content), service: ITvService = Depends(get_tv_service)):
    """
        Returns the most popular series of a genre
        :param genre: the TMDB id of a series genre (e.g. 10759 = Action & Adventure, 35 = Comédie, 18 = Drame)
        :param include_adult: whether adult content is included
        :param service: the service to call to get the info
        :return: the series of the genre / or a 404 error if none were found
        """
    series = service.find_by_genre(genre, include_adult)
    if series:
        return series
    else:
        raise HTTPException(status_code=404, detail="Series not found")


# Watched episodes of the logged-in user.
# Handlers in "def" (not "async def"): the repositories are synchronous (SQLAlchemy, requests to TMDB),
# FastAPI runs them in a threadpool without blocking the event loop.
# Every write returns the updated list of watched episodes of the series.

@tv_router.get("/id/{tv_id}/watched")
def get_tv_watched(tv_id: int, user_id: str = Depends(check_jwt_token), service: ITvWatchedService = Depends(get_tv_watched_service)):
    """
        Returns the episodes of a series watched by the logged-in user
        :return: a list of {season_number, episode_number}
        """
    return service.find_watched(user_id, tv_id)


@tv_router.put("/id/{tv_id}/season/{season_number}/episode/{episode_number}/watched")
def mark_tv_episode_watched(tv_id: int, season_number: int, episode_number: int, user_id: str = Depends(check_jwt_token), service: ITvWatchedService = Depends(get_tv_watched_service)):
    """
        Marks an episode as watched
        """
    return service.mark_episode(user_id, tv_id, season_number, episode_number)


@tv_router.delete("/id/{tv_id}/season/{season_number}/episode/{episode_number}/watched")
def unmark_tv_episode_watched(tv_id: int, season_number: int, episode_number: int, user_id: str = Depends(check_jwt_token), service: ITvWatchedService = Depends(get_tv_watched_service)):
    """
        Marks an episode as not watched
        """
    return service.unmark_episode(user_id, tv_id, season_number, episode_number)


@tv_router.put("/id/{tv_id}/season/{season_number}/watched")
def mark_tv_season_watched(tv_id: int, season_number: int, user_id: str = Depends(check_jwt_token), service: ITvWatchedService = Depends(get_tv_watched_service)):
    """
        Marks every aired episode of a season as watched
        :return: the updated list / or a 404 error if the season does not exist
        """
    watched = service.mark_season(user_id, tv_id, season_number)
    if watched is None:
        raise HTTPException(status_code=404, detail="Season not found")
    return watched


@tv_router.delete("/id/{tv_id}/season/{season_number}/watched")
def unmark_tv_season_watched(tv_id: int, season_number: int, user_id: str = Depends(check_jwt_token), service: ITvWatchedService = Depends(get_tv_watched_service)):
    """
        Marks every episode of a season as not watched
        """
    return service.unmark_season(user_id, tv_id, season_number)
