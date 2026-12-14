from typing import Protocol, Optional


class ITvWatchedService(Protocol):
    def find_watched(self, user_id: str, tv_id: int) -> list[dict]:
        ...

    def mark_episode(self, user_id: str, tv_id: int, season_number: int, episode_number: int) -> Optional[list[dict]]:
        ...

    def unmark_episode(self, user_id: str, tv_id: int, season_number: int, episode_number: int) -> list[dict]:
        ...

    def mark_season(self, user_id: str, tv_id: int, season_number: int) -> Optional[list[dict]]:
        ...

    def unmark_season(self, user_id: str, tv_id: int, season_number: int) -> list[dict]:
        ...
