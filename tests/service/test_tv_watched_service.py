import datetime
from unittest.mock import Mock

import pytest

from service.tv_watched_service import EpisodeNotAiredError, TvWatchedService

USER_ID = "11111111-1111-1111-1111-111111111111"


@pytest.fixture
def watched_repository():
    repository = Mock()
    repository.find_watched.return_value = [{"season_number": 1, "episode_number": 1}]
    return repository


@pytest.fixture
def tv_repository():
    repository = Mock()
    repository.find_episode.return_value = {"runtime": 62, "air_date": "2011-04-17"}
    return repository


@pytest.fixture
def service(watched_repository, tv_repository):
    return TvWatchedService(watched_repository, tv_repository)


def _date(days: int) -> str:
    return (datetime.date.today() + datetime.timedelta(days=days)).isoformat()


class TestTvWatchedService:

    # Marquer un épisode l'ajoute puis renvoie la liste à jour
    def test_mark_episode(self, service, watched_repository, tv_repository):
        result = service.mark_episode(USER_ID, 1399, 1, 1)

        # La durée de l'épisode est enregistrée avec lui
        tv_repository.find_episode.assert_called_once_with(1399, 1, 1)
        watched_repository.add_watched.assert_called_once_with(USER_ID, 1399, [(1, 1, 62)])
        # Comme un film, la série entre dans l'Historique
        watched_repository.add_to_history.assert_called_once_with(USER_ID, 1399)
        assert result == [{"season_number": 1, "episode_number": 1}]

    # Un épisode inconnu de TMDB n'est pas enregistré
    def test_mark_episode_not_found(self, service, watched_repository, tv_repository):
        tv_repository.find_episode.return_value = None

        assert service.mark_episode(USER_ID, 1399, 1, 99) is None
        watched_repository.add_watched.assert_not_called()
        watched_repository.add_to_history.assert_not_called()

    # Un épisode pas encore sorti (ou sans date) ne peut pas être marqué
    @pytest.mark.parametrize("air_date", [_date(7), None])
    def test_mark_episode_not_aired(self, service, watched_repository, tv_repository, air_date):
        tv_repository.find_episode.return_value = {"runtime": 50, "air_date": air_date}

        with pytest.raises(EpisodeNotAiredError):
            service.mark_episode(USER_ID, 1399, 9, 1)
        watched_repository.add_watched.assert_not_called()
        watched_repository.add_to_history.assert_not_called()

    # Démarquer un épisode le supprime puis renvoie la liste à jour
    def test_unmark_episode(self, service, watched_repository):
        service.unmark_episode(USER_ID, 1399, 1, 1)

        watched_repository.remove_episode.assert_called_once_with(USER_ID, 1399, 1, 1)
        watched_repository.find_watched.assert_called_once_with(USER_ID, 1399)
        # Il reste un épisode vu : la série reste dans l'Historique
        watched_repository.remove_from_history.assert_not_called()

    # Plus aucun épisode vu : la série sort de l'Historique
    def test_unmark_last_episode_removes_from_history(self, service, watched_repository):
        watched_repository.find_watched.return_value = []

        assert service.unmark_episode(USER_ID, 1399, 1, 1) == []
        watched_repository.remove_from_history.assert_called_once_with(USER_ID, 1399)

    # Une saison entière : seuls les épisodes déjà diffusés sont marqués
    def test_mark_season_only_aired_episodes(self, service, watched_repository, tv_repository):
        tv_repository.find_season.return_value = {
            "episodes": [
                {"episode_number": 1, "air_date": _date(-14), "runtime": 58},
                {"episode_number": 2, "air_date": _date(0)},
                {"episode_number": 3, "air_date": _date(7)},
                {"episode_number": 4, "air_date": None},
            ]
        }

        service.mark_season(USER_ID, 1399, 2)

        tv_repository.find_season.assert_called_once_with(1399, 2)
        watched_repository.add_watched.assert_called_once_with(USER_ID, 1399, [(2, 1, 58), (2, 2, None)])
        watched_repository.add_to_history.assert_called_once_with(USER_ID, 1399)

    # Une saison pas encore diffusée : rien n'est vu, la série n'entre pas dans l'Historique
    def test_mark_season_not_aired(self, service, watched_repository, tv_repository):
        tv_repository.find_season.return_value = {"episodes": [{"episode_number": 1, "air_date": _date(7)}]}

        service.mark_season(USER_ID, 1399, 3)

        watched_repository.add_to_history.assert_not_called()

    # Une saison qui n'existe pas renvoie None et n'écrit rien
    def test_mark_season_not_found(self, service, watched_repository, tv_repository):
        tv_repository.find_season.return_value = None

        assert service.mark_season(USER_ID, 1399, 42) is None
        watched_repository.add_watched.assert_not_called()
        watched_repository.add_to_history.assert_not_called()

    # Démarquer une saison supprime tous ses épisodes
    def test_unmark_season(self, service, watched_repository):
        service.unmark_season(USER_ID, 1399, 1)

        watched_repository.remove_season.assert_called_once_with(USER_ID, 1399, 1)
        watched_repository.remove_from_history.assert_not_called()
