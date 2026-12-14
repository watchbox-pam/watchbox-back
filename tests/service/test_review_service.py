import datetime
from unittest.mock import Mock

import pytest

from domain.models.review import Review
from service.review_service import ReviewService

USER_ID = "3f2b8c1e-7a4d-4e9b-9c2a-5d6e7f8a9b0c"


def make_review(**overrides):
    fields = dict(
        id="", rating=None, comment=None, isSpoiler=False, movieId=None, tvId=None, tvEpisodeId=None,
        userId=USER_ID, createdAt=datetime.datetime(2026, 12, 14), user=None,
    )
    fields.update(overrides)
    return Review(**fields)


@pytest.fixture
def repository():
    repo = Mock()
    repo.create_review.return_value = True
    return repo


@pytest.fixture
def playlist_repository():
    repo = Mock()
    repo.get_playlists_by_user_id.return_value = [Mock(id="hist", title="Historique")]
    repo.get_playlist_medias.return_value = []
    return repo


@pytest.fixture
def service(repository, playlist_repository):
    return ReviewService(repository, playlist_repository)


class TestHistory:
    def test_movie_rating_adds_to_history(self, service, playlist_repository):
        service.create_review(make_review(rating=8, movieId=550))
        playlist_repository.add_media_to_playlist.assert_called_once_with("hist", 550)

    def test_tv_rating_does_not_touch_history(self, service, repository, playlist_repository):
        assert service.create_review(make_review(rating=8, tvId=1399, seasonNumber=1)) is True
        playlist_repository.get_playlists_by_user_id.assert_not_called()
        repository.create_review.assert_called_once()

    def test_comment_does_not_touch_history(self, service, playlist_repository):
        service.create_review(make_review(comment="Super", movieId=550))
        playlist_repository.get_playlists_by_user_id.assert_not_called()


class TestTvDelegation:
    def test_get_reviews_by_tv(self, service, repository):
        repository.get_reviews_by_tv.return_value = ["r"]
        assert service.get_reviews_by_tv(1399, 1, 2, USER_ID) == ["r"]
        repository.get_reviews_by_tv.assert_called_once_with(1399, 1, 2, USER_ID)

    def test_get_user_tv_rating(self, service, repository):
        repository.get_user_tv_rating.return_value = 7
        assert service.get_user_tv_rating(1399, None, None, USER_ID) == 7
        repository.get_user_tv_rating.assert_called_once_with(1399, None, None, USER_ID)
