import repository.recommendation_repository as module
from domain.models.movie_recommendation import MovieRecommendation
from repository.recommendation_repository import RecommendationRepository


def movie(movie_id, genres=(28,)):
    return MovieRecommendation(id=movie_id, weight=0, popularity=1.0, poster_path="", title=str(movie_id),
                               genres=list(genres), keywords=[], credits=[])


def test_catalogue_is_loaded_once_and_filtered(monkeypatch):
    module._cache.movies = None
    calls = []

    def fake_load(self):
        calls.append(1)
        return {1: movie(1), 2: movie(2, (18, 35)), 3: movie(3)}, {3}

    monkeypatch.setattr(RecommendationRepository, "_load_catalogue", fake_load)
    repo = RecommendationRepository()

    found = repo.find_candidates([1, 2, 3, 99])
    assert [m.id for m in found] == [1, 2]                       # film adulte et id inconnu écartés
    assert [m.id for m in repo.find_candidates([3], include_adult=True)] == [3]
    assert repo.get_movie_genres()[2] == {18, 35}
    assert len(calls) == 1                                       # un seul chargement

    found[0].weight = 42                                         # les services écrivent leur score
    assert repo.find_candidates([1])[0].weight == 0              # sans toucher au cache
    module._cache.movies = None
