from typing import Protocol, List
from domain.models.movie_list_item import MovieListItem
from domain.models.emotion import Emotion

class IRecommendationService(Protocol):
    def get_by_emotion(self, emotion: Emotion, limit: int = 10) -> List[MovieListItem]:
        ...

    def get_because_you_liked(self, user_id: str, limit: int = 20, include_adult: bool = False) -> dict:
        ...

    def get_recommendations(self, emotion: Emotion | None, user_id: str, limit: int = 10, exclude_ids: list[int] | None = None, include_adult: bool = False):
        ...