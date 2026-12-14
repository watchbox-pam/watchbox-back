import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from unittest.mock import Mock

from api.reviewRouter import review_router, get_review_service, get_review_repository
from api.auth.verify_auth_token import check_jwt_token

USER_ID = "3f2b8c1e-7a4d-4e9b-9c2a-5d6e7f8a9b0c"


def review_body(**overrides):
    body = {
        "id": "",
        "rating": None,
        "comment": None,
        "isSpoiler": False,
        "movieId": None,
        "tvId": None,
        "tvEpisodeId": None,
        "userId": USER_ID,
        "createdAt": "2026-12-14T10:00:00",
        "user": None,
    }
    body.update(overrides)
    return body


@pytest.fixture
def mock_service():
    service = Mock()
    service.create_review.return_value = True
    service.get_reviews_by_tv.return_value = []
    service.get_user_tv_rating.return_value = 8
    return service


@pytest.fixture
def mock_repo():
    repo = Mock()
    repo.increment_counter.return_value = 1
    return repo


@pytest.fixture
def client(mock_service, mock_repo):
    app = FastAPI()
    app.include_router(review_router)
    app.dependency_overrides[get_review_service] = lambda: mock_service
    app.dependency_overrides[get_review_repository] = lambda: mock_repo
    app.dependency_overrides[check_jwt_token] = lambda: USER_ID
    return TestClient(app)


class TestTvReviews:
    def test_serie_reviews(self, client, mock_service):
        response = client.get("/reviews/tv/1399")
        assert response.status_code == 200
        mock_service.get_reviews_by_tv.assert_called_once_with(1399, None, None, USER_ID)

    def test_season_reviews(self, client, mock_service):
        client.get("/reviews/tv/1399?season=2")
        mock_service.get_reviews_by_tv.assert_called_once_with(1399, 2, None, USER_ID)

    def test_episode_reviews(self, client, mock_service):
        client.get("/reviews/tv/1399?season=2&episode=5")
        mock_service.get_reviews_by_tv.assert_called_once_with(1399, 2, 5, USER_ID)

    def test_episode_without_season(self, client, mock_service):
        response = client.get("/reviews/tv/1399?episode=5")
        assert response.status_code == 400
        mock_service.get_reviews_by_tv.assert_not_called()

    def test_my_episode_rating(self, client, mock_service):
        response = client.get("/reviews/tv/1399/me?season=1&episode=2")
        assert response.status_code == 200
        assert response.json() == {"rating": 8}
        mock_service.get_user_tv_rating.assert_called_once_with(1399, 1, 2, USER_ID)

    def test_my_rating_episode_without_season(self, client):
        assert client.get("/reviews/tv/1399/me?episode=2").status_code == 400


class TestCreateReview:
    def test_episode_review_passes_target(self, client, mock_service):
        response = client.post("/reviews", json=review_body(
            comment="Quel final !", tvId=1399, seasonNumber=1, episodeNumber=9
        ))
        assert response.status_code == 200
        review = mock_service.create_review.call_args.args[0]
        assert (review.tvId, review.seasonNumber, review.episodeNumber) == (1399, 1, 9)
        assert str(review.userId) == USER_ID

    def test_tv_rating_does_not_count_for_training(self, client, mock_repo):
        client.post("/reviews", json=review_body(rating=8, tvId=1399))
        mock_repo.increment_counter.assert_not_called()

    def test_movie_rating_counts_for_training(self, client, mock_repo):
        client.post("/reviews", json=review_body(rating=8, movieId=550))
        mock_repo.increment_counter.assert_called_once()

    def test_invalid_target_returns_400(self, client, mock_service):
        mock_service.create_review.side_effect = ValueError("Épisode sans saison")
        response = client.post("/reviews", json=review_body(comment="x", tvId=1399, episodeNumber=3))
        assert response.status_code == 400
        assert response.json()["detail"] == "Épisode sans saison"
