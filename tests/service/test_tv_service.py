from unittest.mock import Mock

import pytest

from service.tv_service import TvService

SERIES = {
    "id": 1399,
    "name": "Game of Thrones",
    "seasons": [{"season_number": n} for n in (0, 1, 2, 3)],
}
SEASON = {"id": 3624, "season_number": 1, "name": "Saison 1", "episodes": [{"id": 63056, "episode_number": 1}]}
EPISODE = {"id": 63056, "episode_number": 1, "name": "L'hiver vient"}


@pytest.fixture
def repository():
    repository = Mock()
    repository.find_by_id.return_value = SERIES
    repository.find_season.return_value = SEASON
    repository.find_episode.return_value = EPISODE
    return repository


@pytest.fixture
def service(repository):
    return TvService(repository)


class TestTvServiceAdultFilter:

    # La saison passe le filtre adulte à la série
    def test_find_season(self, service, repository):
        season = service.find_season(1399, 1, False)

        assert season["serie_name"] == "Game of Thrones"
        repository.find_by_id.assert_called_once_with(1399, False)

    # Saison d'une série adulte avec le contenu adulte désactivé : la série est filtrée, donc pas de saison
    def test_find_season_adult_series_filtered(self, service, repository):
        repository.find_by_id.return_value = None

        assert service.find_season(1399, 1, False) is None

    # L'épisode passe le filtre adulte à la série
    def test_find_episode(self, service, repository):
        episode = service.find_episode(1399, 1, 1, True)

        assert episode["serie_name"] == "Game of Thrones"
        repository.find_by_id.assert_called_once_with(1399, True)

    # Épisode d'une série adulte avec le contenu adulte désactivé : pas d'épisode
    def test_find_episode_adult_series_filtered(self, service, repository):
        repository.find_by_id.return_value = None

        assert service.find_episode(1399, 1, 1, False) is None


class TestTvServiceSeasonNavigation:

    # Saison du milieu : la précédente et la suivante
    def test_middle_season(self, service):
        season = service.find_season(1399, 2, False)

        assert season["previous_season"] == 1
        assert season["next_season"] == 3

    # Première saison : pas de précédente, les épisodes spéciaux (saison 0) ne comptent pas
    def test_first_season(self, service):
        season = service.find_season(1399, 1, False)

        assert season["previous_season"] is None
        assert season["next_season"] == 2

    # Dernière saison : pas de suivante
    def test_last_season(self, service):
        season = service.find_season(1399, 3, False)

        assert season["previous_season"] == 2
        assert season["next_season"] is None
