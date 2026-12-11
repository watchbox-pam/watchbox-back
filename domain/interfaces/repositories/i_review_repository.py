from typing import Protocol, List

from domain.models.review import Review


class IReviewRepository(Protocol):
    def create_review(self, review: Review) -> bool:
        ...

    def get_reviews_by_media(self, media_id: int, current_user_id: str) -> List[Review]:
        ...

    def toggle_like(self, review_id: int, user_id: str) -> dict:
        ...