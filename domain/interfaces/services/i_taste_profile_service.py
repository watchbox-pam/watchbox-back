from typing import Protocol

from domain.models.taste_profile import TasteProfile


class ITasteProfileService(Protocol):
    def build_profile(self, user_id: str, top_n: int = 8) -> TasteProfile:
        ...
