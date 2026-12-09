from typing import Literal

from fastapi import APIRouter
from fastapi.params import Depends
from starlette.exceptions import HTTPException

from api.auth.verify_auth_token import get_adult_content
from domain.interfaces.repositories.i_tv_repository import ITvRepository
from domain.interfaces.services.i_tv_service import ITvService
from repository.tv_repository import TvRepository
from service.tv_service import TvService

tv_router = APIRouter(prefix="/tv", tags=["TV"])


def get_tv_service() -> ITvService:
    repository: ITvRepository = TvRepository()
    return TvService(repository)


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
