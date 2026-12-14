from typing import Protocol, List

from domain.models.review import Review


class IReviewRepository(Protocol):
    def create_review(self, review: Review) -> bool:
        ...

    def get_reviews_by_media(self, media_id: int, current_user_id: str) -> List[Review]:
        ...

    def get_user_rating(self, media_id: int, user_id: str) -> int | None:
        ...

    def get_reviews_by_tv(
        self, tv_id: int, season_number: int | None, episode_number: int | None, current_user_id: str
    ) -> List[Review]:
        ...

    def get_user_tv_rating(
        self, tv_id: int, season_number: int | None, episode_number: int | None, user_id: str
    ) -> int | None:
        ...

    def toggle_like(self, review_id: int, user_id: str) -> dict:
        ...

    def delete_review(self, review_id: int, user_id: str) -> None:
        ...

    def update_review(self, review_id: int, user_id: str, comment: str, is_spoiler: bool) -> None:
        ...

    def report_review(self, review_id: int, user_id: str, reason: str) -> None:
        ...
