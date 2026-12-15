import datetime
from typing import Optional

from domain.interfaces.repositories.i_tv_repository import ITvRepository
from domain.interfaces.repositories.i_tv_watched_repository import ITvWatchedRepository
from domain.interfaces.services.i_tv_watched_service import ITvWatchedService


class EpisodeNotAiredError(Exception):
    """The episode has no air date yet, or airs later: it cannot be watched."""


def is_aired(air_date: Optional[str]) -> bool:
    return bool(air_date) and air_date <= datetime.date.today().isoformat()


class TvWatchedService(ITvWatchedService):
    def __init__(self, watched_repository: ITvWatchedRepository, tv_repository: ITvRepository):
        self.watched_repository = watched_repository
        self.tv_repository = tv_repository

    # Every write returns the updated list, so the app can refresh its state in one call.
    # Like movies, a series with at least one watched episode is in the "Historique" playlist:
    # it is added (or moved back to the top) when an episode is watched,
    # and removed when no watched episode is left.

    def find_watched(self, user_id: str, tv_id: int) -> list[dict]:
        return self.watched_repository.find_watched(user_id, tv_id)

    def mark_episode(self, user_id: str, tv_id: int, season_number: int, episode_number: int) -> Optional[list[dict]]:
        # The runtime is saved with the episode: the time spent on series is computed without TMDB
        episode = self.tv_repository.find_episode(tv_id, season_number, episode_number)
        if not episode:
            return None
        if not is_aired(episode.get("air_date")):
            raise EpisodeNotAiredError()

        self.watched_repository.add_watched(user_id, tv_id, [(season_number, episode_number, episode.get("runtime"))])
        self.watched_repository.add_to_history(user_id, tv_id)
        return self.find_watched(user_id, tv_id)

    def unmark_episode(self, user_id: str, tv_id: int, season_number: int, episode_number: int) -> list[dict]:
        self.watched_repository.remove_episode(user_id, tv_id, season_number, episode_number)
        return self._remaining(user_id, tv_id)

    def mark_season(self, user_id: str, tv_id: int, season_number: int) -> Optional[list[dict]]:
        season = self.tv_repository.find_season(tv_id, season_number)
        if not season:
            return None

        # Only the episodes already aired: the next ones can't have been watched yet
        episodes = [
            (season_number, e["episode_number"], e.get("runtime"))
            for e in season.get("episodes") or []
            if is_aired(e.get("air_date"))
        ]

        self.watched_repository.add_watched(user_id, tv_id, episodes)
        if episodes:
            self.watched_repository.add_to_history(user_id, tv_id)
        return self.find_watched(user_id, tv_id)

    def unmark_season(self, user_id: str, tv_id: int, season_number: int) -> list[dict]:
        self.watched_repository.remove_season(user_id, tv_id, season_number)
        return self._remaining(user_id, tv_id)

    def _remaining(self, user_id: str, tv_id: int) -> list[dict]:
        watched = self.find_watched(user_id, tv_id)
        if not watched:
            self.watched_repository.remove_from_history(user_id, tv_id)
        return watched
