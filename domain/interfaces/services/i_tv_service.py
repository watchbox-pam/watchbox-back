from typing import Protocol, Optional

from domain.models.tv import PopularTvList


class ITvService(Protocol):
    def find_episode(self, tv_id: int, season_number: int, episode_number: int, include_adult: bool) -> Optional[dict]:
        ...

    def find_season(self, tv_id: int, season_number: int, include_adult: bool) -> Optional[dict]:
        ...

    def find_by_id(self, tv_id: int, include_adult: bool) -> Optional[dict]:
        ...

    def find_by_time_window(self, time_window: str, page: int, include_adult: bool) -> Optional[PopularTvList]:
        ...

    def find_by_genre(self, genre: int, include_adult: bool) -> Optional[PopularTvList]:
        ...
