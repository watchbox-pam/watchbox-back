import datetime
import uuid
from typing import List

from domain.interfaces.repositories.i_playlist_repository import IPlaylistRepository
from domain.interfaces.repositories.i_review_repository import IReviewRepository
from domain.interfaces.services.i_review_service import IReviewService
from domain.models.playlist import Playlist
from domain.models.review import Review


class ReviewService(IReviewService):
    def __init__(self, repository: IReviewRepository, playlist_repository: IPlaylistRepository):
        self.repository = repository
        self.playlist_repository = playlist_repository

    def create_review(self, review: Review) -> bool:
        # Seule une note signifie que le film a été vu : un simple commentaire ne l'ajoute pas à l'Historique.
        # Les séries y entrent quand un épisode est marqué vu, pas par une note.
        if review.rating is not None and review.movieId is not None:
            self._add_to_history(review)

        return self.repository.create_review(review)

    def _add_to_history(self, review: Review) -> None:
        user_playlists = self.playlist_repository.get_playlists_by_user_id(review.userId)
        user_history_id: str = ""
        for item in user_playlists:
            if item.title == "Historique":
                user_history_id = str(item.id)
                break

        # Compte sans playlist « Historique » (création à l'inscription échouée) : on la recrée
        if not user_history_id:
            history = Playlist(
                id=str(uuid.uuid4()),
                user_id=str(review.userId),
                title="Historique",
                created_at=datetime.datetime.now(datetime.timezone.utc),
                is_private=True,
            )
            if not self.playlist_repository.create_playlist(history):
                raise Exception("Impossible de créer la playlist Historique")
            user_history_id = history.id

        user_history = self.playlist_repository.get_playlist_medias(user_history_id)
        movie_in_history: bool = next((True for ele in user_history if ele.movie_id == review.movieId), False)

        if movie_in_history:
            self.playlist_repository.touch_media_in_playlist(user_history_id, review.movieId)
        else:
            self.playlist_repository.add_media_to_playlist(user_history_id, review.movieId)

    def get_reviews_by_media(self, media_id: int, current_user_id: str) -> List[Review]:
        return self.repository.get_reviews_by_media(media_id, current_user_id)

    def get_user_rating(self, media_id: int, user_id: str) -> int | None:
        return self.repository.get_user_rating(media_id, user_id)

    def get_reviews_by_tv(
        self, tv_id: int, season_number: int | None, episode_number: int | None, current_user_id: str
    ) -> List[Review]:
        return self.repository.get_reviews_by_tv(tv_id, season_number, episode_number, current_user_id)

    def get_user_tv_rating(
        self, tv_id: int, season_number: int | None, episode_number: int | None, user_id: str
    ) -> int | None:
        return self.repository.get_user_tv_rating(tv_id, season_number, episode_number, user_id)

    def toggle_like(self, review_id: int, user_id: str) -> dict:
        return self.repository.toggle_like(review_id, user_id)

    def delete_review(self, review_id: int, user_id: str) -> None:
        self.repository.delete_review(review_id, user_id)

    def update_review(self, review_id: int, user_id: str, comment: str, is_spoiler: bool) -> None:
        self.repository.update_review(review_id, user_id, comment, is_spoiler)

    def report_review(self, review_id: int, user_id: str, reason: str) -> None:
        self.repository.report_review(review_id, user_id, reason)
