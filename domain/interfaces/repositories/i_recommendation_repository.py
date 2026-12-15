from datetime import date
from typing import Dict, Protocol, List, Set

from domain.models.movie_recommendation import MovieRecommendation
from domain.models.movie_review import MovieReview


class IRecommendationRepository(Protocol):
    def find_by_ids_recommendation(self, ids: List[int]) -> List[MovieRecommendation]:
        ...

    def find_candidates(self, movie_ids: List[int], include_adult: bool = False) -> List[MovieRecommendation]:
        ...

    def get_movie_genres(self) -> Dict[int, Set[int]]:
        ...

    def find_with_review(self, user_id: str, movie_ids: List[int]) -> List[MovieReview]:
        ...

    def get_all_reviews(self) -> List[dict]:
        ...

    def get_swipe_movie_ids(self, user_id: str) -> List[int]:
        ...

    def get_all_implicit_feedback(self) -> List[dict]:
        ...

    def get_skip_movie_ids(self, user_id: str) -> List[int]:
        ...

    def get_user_birth_year(self, user_id: str) -> int | None:
        ...

    def get_liked_movie_ids(self, user_id: str, min_rating: int, limit: int, before: date) -> List[int]:
        ...
