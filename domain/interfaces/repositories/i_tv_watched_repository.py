from typing import Optional, Protocol


class ITvWatchedRepository(Protocol):
    def find_watched(self, user_id: str, tv_id: int) -> list[dict]:
        ...

    def add_watched(self, user_id: str, tv_id: int, episodes: list[tuple[int, int, Optional[int]]]) -> None:
        ...

    def remove_episode(self, user_id: str, tv_id: int, season_number: int, episode_number: int) -> None:
        ...

    def remove_season(self, user_id: str, tv_id: int, season_number: int) -> None:
        ...

    def add_to_history(self, user_id: str, tv_id: int) -> None:
        ...

    def remove_from_history(self, user_id: str, tv_id: int) -> None:
        ...
