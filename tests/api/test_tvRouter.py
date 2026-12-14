import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from unittest.mock import Mock

from api.tvRouter import tv_router, get_tv_service, get_tv_watched_service
from service.tv_watched_service import EpisodeNotAiredError
from api.auth.verify_auth_token import check_jwt_token, get_adult_content
from domain.models.tv import PopularTvList


# Fixture pour simuler le service de séries
@pytest.fixture
def mock_tv_service():
    service = Mock()

    # Détail d'une série simulée
    service.find_by_id.return_value = {
        "id": 1399,
        "name": "Game of Thrones",
        "original_name": "Game of Thrones",
        "overview": "Neuf familles nobles se battent pour le contrôle de Westeros.",
        "poster_path": "/poster.jpg",
        "backdrop_path": "/backdrop.jpg",
        "first_air_date": "2011-04-17",
        "last_air_date": "2019-05-19",
        "in_production": False,
        "number_of_seasons": 8,
        "number_of_episodes": 73,
        "genres": [{"id": 18, "name": "Drame"}],
        "seasons": [{"season_number": 1, "name": "Saison 1", "episode_count": 10}],
        "age_restriction": "16",
        "video_key": "video_key",
        "providers": [{"provider_id": 1899, "provider_name": "Max"}],
    }

    # Détail d'une saison simulée
    service.find_season.return_value = {
        "id": 3624,
        "name": "Saison 1",
        "season_number": 1,
        "serie_name": "Game of Thrones",
        "total_runtime": 567,
        "episodes": [{"episode_number": 1, "name": "L'hiver vient"}],
        "casting": [{"name": "Emilia Clarke", "character": "Daenerys Targaryen"}],
    }

    # Détail d'un épisode simulé
    service.find_episode.return_value = {
        "id": 63056,
        "tv_id": 1399,
        "season_number": 1,
        "episode_number": 1,
        "name": "L'hiver vient",
        "serie_name": "Game of Thrones",
        "directors": [{"name": "Tim Van Patten"}],
        "previous_episode": None,
        "next_episode": {"season_number": 1, "episode_number": 2},
    }

    # Séries populaires simulées
    service.find_by_time_window.return_value = PopularTvList(
        page=1,
        results=[{"id": 1399, "name": "Game of Thrones", "poster_path": "/poster.jpg"}],
        total_pages=5,
        total_results=100,
    )

    return service


USER_ID = "11111111-1111-1111-1111-111111111111"
WATCHED = [{"season_number": 1, "episode_number": 1}, {"season_number": 1, "episode_number": 2}]


# Fixture pour simuler le service des épisodes vus
@pytest.fixture
def mock_watched_service():
    service = Mock()
    service.find_watched.return_value = WATCHED
    service.mark_episode.return_value = WATCHED
    service.unmark_episode.return_value = WATCHED[:1]
    service.mark_season.return_value = WATCHED
    service.unmark_season.return_value = []
    return service


# Fixture pour l'application FastAPI avec dépendances simulées
@pytest.fixture
def test_app(mock_tv_service, mock_watched_service):
    app = FastAPI()

    # Injection de dépendances pour utiliser le service simulé
    app.dependency_overrides[get_tv_service] = lambda: mock_tv_service
    app.dependency_overrides[get_tv_watched_service] = lambda: mock_watched_service
    app.dependency_overrides[get_adult_content] = lambda: False
    app.dependency_overrides[check_jwt_token] = lambda: USER_ID

    app.include_router(tv_router)
    return app


# Fixture pour le client de test
@pytest.fixture
def client(test_app):
    return TestClient(test_app)


class TestTvRouter:

    # Test de la route pour récupérer une série par ID
    def test_get_tv_by_id(self, client, mock_tv_service):
        response = client.get("/tv/id/1399")

        assert response.status_code == 200
        data = response.json()
        assert data["id"] == 1399
        assert data["name"] == "Game of Thrones"
        assert data["number_of_seasons"] == 8
        assert data["age_restriction"] == "16"
        mock_tv_service.find_by_id.assert_called_once_with(1399, False)

    # Test de la route pour récupérer une série par ID qui n'existe pas
    def test_get_tv_by_id_not_found(self, client, mock_tv_service):
        mock_tv_service.find_by_id.return_value = None

        response = client.get("/tv/id/999")

        assert response.status_code == 404
        assert response.json()["detail"] == "Series not found"
        mock_tv_service.find_by_id.assert_called_once_with(999, False)

    # Test de la route avec le contenu adulte autorisé
    def test_get_tv_by_id_with_adult_content(self, test_app, mock_tv_service):
        test_app.dependency_overrides[get_adult_content] = lambda: True

        response = TestClient(test_app).get("/tv/id/1399")

        assert response.status_code == 200
        mock_tv_service.find_by_id.assert_called_once_with(1399, True)

    # Test de la route avec un ID invalide
    def test_get_tv_by_id_invalid_id(self, client, mock_tv_service):
        response = client.get("/tv/id/abc")

        assert response.status_code == 422
        mock_tv_service.find_by_id.assert_not_called()

    # Test de la route pour récupérer une saison
    def test_get_tv_season(self, client, mock_tv_service):
        response = client.get("/tv/id/1399/season/1")

        assert response.status_code == 200
        data = response.json()
        assert data["season_number"] == 1
        assert data["serie_name"] == "Game of Thrones"
        assert len(data["episodes"]) == 1
        mock_tv_service.find_season.assert_called_once_with(1399, 1, False)

    # Test de la route pour récupérer une saison qui n'existe pas
    def test_get_tv_season_not_found(self, client, mock_tv_service):
        mock_tv_service.find_season.return_value = None

        response = client.get("/tv/id/1399/season/42")

        assert response.status_code == 404
        assert response.json()["detail"] == "Season not found"
        mock_tv_service.find_season.assert_called_once_with(1399, 42, False)

    # Test de la route pour récupérer un épisode
    def test_get_tv_episode(self, client, mock_tv_service):
        response = client.get("/tv/id/1399/season/1/episode/1")

        assert response.status_code == 200
        data = response.json()
        assert data["name"] == "L'hiver vient"
        assert data["previous_episode"] is None
        assert data["next_episode"] == {"season_number": 1, "episode_number": 2}
        mock_tv_service.find_episode.assert_called_once_with(1399, 1, 1, False)

    # Test de la route pour récupérer un épisode qui n'existe pas
    def test_get_tv_episode_not_found(self, client, mock_tv_service):
        mock_tv_service.find_episode.return_value = None

        response = client.get("/tv/id/1399/season/1/episode/99")

        assert response.status_code == 404
        assert response.json()["detail"] == "Episode not found"
        mock_tv_service.find_episode.assert_called_once_with(1399, 1, 99, False)

    # Test de la route pour récupérer les séries populaires de la semaine
    def test_get_tv_by_time_window(self, client, mock_tv_service):
        response = client.get("/tv/popular/week?page=1")

        assert response.status_code == 200
        data = response.json()
        assert data["page"] == 1
        assert data["total_pages"] == 5
        assert data["total_results"] == 100
        assert data["results"][0]["id"] == 1399
        mock_tv_service.find_by_time_window.assert_called_once_with("week", 1, False)

    # Test de la page par défaut pour les séries populaires du jour
    def test_get_tv_by_time_window_default_page(self, client, mock_tv_service):
        response = client.get("/tv/popular/day")

        assert response.status_code == 200
        mock_tv_service.find_by_time_window.assert_called_once_with("day", 1, False)

    # Test des séries populaires sans résultat
    def test_get_tv_by_time_window_not_found(self, client, mock_tv_service):
        mock_tv_service.find_by_time_window.return_value = None

        response = client.get("/tv/popular/week")

        assert response.status_code == 404
        assert response.json()["detail"] == "Series not found"

    # Test d'une période invalide (seuls "day" et "week" sont acceptés)
    def test_get_tv_by_time_window_invalid(self, client, mock_tv_service):
        response = client.get("/tv/popular/decade")

        assert response.status_code == 422
        mock_tv_service.find_by_time_window.assert_not_called()


class TestTvGenreRouter:

    # Test des séries populaires d'un genre
    def test_get_tv_by_genre(self, client, mock_tv_service):
        mock_tv_service.find_by_genre.return_value = PopularTvList(
            page=1, results=[{"id": 1399, "name": "Game of Thrones"}], total_pages=1, total_results=1
        )

        response = client.get("/tv/genres/10759")

        assert response.status_code == 200
        assert response.json()["results"][0]["id"] == 1399
        mock_tv_service.find_by_genre.assert_called_once_with(10759, False)

    # Test d'un genre sans résultat
    def test_get_tv_by_genre_not_found(self, client, mock_tv_service):
        mock_tv_service.find_by_genre.return_value = None

        response = client.get("/tv/genres/99999")

        assert response.status_code == 404
        assert response.json()["detail"] == "Series not found"


class TestTvWatchedRouter:

    # Test de la liste des épisodes vus d'une série
    def test_get_watched(self, client, mock_watched_service):
        response = client.get("/tv/id/1399/watched")

        assert response.status_code == 200
        assert response.json() == WATCHED
        mock_watched_service.find_watched.assert_called_once_with(USER_ID, 1399)

    # Test pour marquer un épisode comme vu
    def test_mark_episode(self, client, mock_watched_service):
        response = client.put("/tv/id/1399/season/1/episode/2/watched")

        assert response.status_code == 200
        assert response.json() == WATCHED
        mock_watched_service.mark_episode.assert_called_once_with(USER_ID, 1399, 1, 2)

    # Test pour marquer un épisode pas encore sorti
    def test_mark_episode_not_aired(self, client, mock_watched_service):
        mock_watched_service.mark_episode.side_effect = EpisodeNotAiredError()

        response = client.put("/tv/id/1399/season/9/episode/1/watched")

        assert response.status_code == 400
        assert response.json()["detail"] == "Episode not aired yet"

    # Test pour marquer un épisode qui n'existe pas
    def test_mark_episode_not_found(self, client, mock_watched_service):
        mock_watched_service.mark_episode.return_value = None

        response = client.put("/tv/id/1399/season/1/episode/99/watched")

        assert response.status_code == 404
        assert response.json()["detail"] == "Episode not found"

    # Test pour marquer un épisode comme non vu
    def test_unmark_episode(self, client, mock_watched_service):
        response = client.delete("/tv/id/1399/season/1/episode/2/watched")

        assert response.status_code == 200
        assert response.json() == WATCHED[:1]
        mock_watched_service.unmark_episode.assert_called_once_with(USER_ID, 1399, 1, 2)

    # Test pour marquer une saison entière comme vue
    def test_mark_season(self, client, mock_watched_service):
        response = client.put("/tv/id/1399/season/1/watched")

        assert response.status_code == 200
        mock_watched_service.mark_season.assert_called_once_with(USER_ID, 1399, 1)

    # Test pour marquer une saison qui n'existe pas
    def test_mark_season_not_found(self, client, mock_watched_service):
        mock_watched_service.mark_season.return_value = None

        response = client.put("/tv/id/1399/season/42/watched")

        assert response.status_code == 404
        assert response.json()["detail"] == "Season not found"

    # Test pour marquer une saison entière comme non vue
    def test_unmark_season(self, client, mock_watched_service):
        response = client.delete("/tv/id/1399/season/1/watched")

        assert response.status_code == 200
        assert response.json() == []
        mock_watched_service.unmark_season.assert_called_once_with(USER_ID, 1399, 1)
