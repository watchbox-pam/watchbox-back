import uuid
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from unittest.mock import Mock

import service.recommendation_service as reco
from api.auth.verify_auth_token import get_adult_content
from api.recommendationRouter import get_current_user, get_recommendation_service, recommendation_router
from domain.models.emotion import Emotion
from domain.models.movie_recommendation import MovieRecommendation
from domain.models.movie_review import MovieReview

USER_ID = "11111111-1111-1111-1111-111111111111"
ACTION, COMEDIE, HORREUR, DRAME = 28, 35, 27, 18
LIKED_KEYWORD, OTHER_KEYWORD = 1, 2


def movie(movie_id, genres, keywords=(), popularity=50.0):
    return MovieRecommendation(id=movie_id, weight=0, popularity=popularity, poster_path=f"/{movie_id}.jpg",
                               title=f"Film {movie_id}", genres=list(genres), keywords=list(keywords), credits=[])


class FakeRecommendationRepository:
    def __init__(self, catalogue, history_ratings=None):
        self.catalogue = catalogue
        self.history_ratings = history_ratings or {}
        self.requested_candidates = None

    def get_movie_genres(self):
        return {m.id: set(m.genres) for m in self.catalogue}

    def find_candidates(self, movie_ids, include_adult=False):
        self.requested_candidates = sorted(movie_ids)
        return [movie(m.id, m.genres, m.keywords, m.popularity) for m in self.catalogue if m.id in movie_ids]

    def find_by_ids_recommendation(self, ids):
        return [movie(m.id, m.genres, m.keywords, m.popularity) for m in self.catalogue if m.id in ids]

    def find_with_review(self, user_id, movie_ids):
        return [MovieReview(rating=r, movie_id=i, user_id=uuid.UUID(USER_ID)) for i, r in self.history_ratings.items()]

    def get_skip_movie_ids(self, user_id):
        return []

    def get_swipe_movie_ids(self, user_id):
        return []

    def get_user_birth_year(self, user_id):
        return None

    def get_liked_movie_ids(self, user_id, min_rating, limit, before):
        return [i for i, r in self.history_ratings.items() if r >= min_rating][:limit]


class FakePlaylistRepository:
    def __init__(self, history_ids):
        self.history_ids = history_ids

    def get_playlists_by_user_id(self, user_id):
        return [SimpleNamespace(id="h", title="Historique"), SimpleNamespace(id="w", title="Watchlist"),
                SimpleNamespace(id="f", title="Favoris")]

    def get_playlist_medias(self, playlist_id):
        ids = self.history_ids if playlist_id == "h" else []
        return [SimpleNamespace(movie_id=i) for i in ids]


@pytest.fixture(autouse=True)
def no_ml(monkeypatch):
    monkeypatch.setattr(reco, "get_ml", lambda: None)


def make_service(catalogue, history_ratings=None):
    repo = FakeRecommendationRepository(catalogue, history_ratings)
    return reco.RecommendationService(repo, FakePlaylistRepository(list(history_ratings or {}))), repo


CATALOGUE = [
    movie(1, [ACTION], [LIKED_KEYWORD]),
    movie(2, [COMEDIE], [LIKED_KEYWORD]),
    movie(3, [HORREUR], [LIKED_KEYWORD]),
    movie(4, [DRAME], [OTHER_KEYWORD]),
    movie(5, [COMEDIE], [OTHER_KEYWORD]),
]


def test_home_uses_whole_catalogue_while_emotion_filters_it():
    service, repo = make_service(CATALOGUE + [movie(100, [ACTION], [LIKED_KEYWORD])], history_ratings={100: 9})

    service.get_recommendations(None, USER_ID, limit=10)
    home_candidates = repo.requested_candidates
    service.get_recommendations(Emotion.RIRE, USER_ID, limit=10)

    assert home_candidates == [1, 2, 3, 4, 5, 100]
    assert len(repo.requested_candidates) < len(home_candidates)


def test_home_excludes_seen_films_and_ranks_by_taste_only():
    service, _ = make_service(CATALOGUE + [movie(100, [ACTION], [LIKED_KEYWORD])], history_ratings={100: 9})

    recos = service.get_recommendations(None, USER_ID, limit=3)

    assert 100 not in [m.id for m in recos]
    assert {m.id for m in recos} == {1, 2, 3}


def test_home_returns_nothing_in_cold_start():
    service, _ = make_service(CATALOGUE)

    assert service.get_recommendations(None, USER_ID, limit=10) == []


def test_emotion_reco_still_has_cold_start_fallback():
    service, _ = make_service(CATALOGUE)

    assert service.get_recommendations(Emotion.RIRE, USER_ID, limit=10) != []


def test_because_you_liked_returns_nothing_without_likes():
    service, _ = make_service(CATALOGUE, history_ratings={100: 3})

    assert service.get_because_you_liked(USER_ID) == {"anchor": None, "movies": []}


def test_because_you_liked_proposes_films_close_to_a_liked_one():
    service, _ = make_service(CATALOGUE + [movie(100, [ACTION], [LIKED_KEYWORD])], history_ratings={100: 9})

    result = service.get_because_you_liked(USER_ID)

    assert result["anchor"] == {"id": 100, "title": "Film 100"}
    ids = [m.id for m in result["movies"]]
    assert ids[0] == 1
    assert set(ids) == {1, 2, 3}


def test_because_you_liked_excludes_seen_films():
    service, _ = make_service(CATALOGUE + [movie(100, [ACTION], [LIKED_KEYWORD])], history_ratings={100: 9, 2: 3})

    ids = [m.id for m in service.get_because_you_liked(USER_ID)["movies"]]

    assert 2 not in ids and 100 not in ids


def test_because_you_liked_route():
    service = Mock()
    service.get_because_you_liked.return_value = {"anchor": None, "movies": []}
    app = FastAPI()
    app.include_router(recommendation_router)
    app.dependency_overrides[get_current_user] = lambda: USER_ID
    app.dependency_overrides[get_adult_content] = lambda: False
    app.dependency_overrides[get_recommendation_service] = lambda: service

    response = TestClient(app).get("/recommendations/because-you-liked?limit=8")

    assert response.status_code == 200
    service.get_because_you_liked.assert_called_once_with(USER_ID, limit=8, include_adult=False)


def test_home_route():
    service = Mock()
    service.get_recommendations.return_value = []
    app = FastAPI()
    app.include_router(recommendation_router)
    app.dependency_overrides[get_current_user] = lambda: USER_ID
    app.dependency_overrides[get_adult_content] = lambda: False
    app.dependency_overrides[get_recommendation_service] = lambda: service
    client = TestClient(app)

    response = client.get("/recommendations/home")

    assert response.status_code == 200
    service.get_recommendations.assert_called_once_with(None, USER_ID, limit=20, include_adult=False)
    assert client.get("/recommendations/home?limit=100").status_code == 422
