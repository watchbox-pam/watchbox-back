from datetime import date

from domain.models.movie_recommendation import MovieRecommendation
from domain.models.taste_profile import TasteProfile, WeightedItem
from service.home_themes_service import HomeThemesService

ACTOR, DIRECTOR = 96, 537
DICAPRIO, NOLAN = 6193, 525


def movie(i, genres, year=2010, people=(), popularity=None):
    return MovieRecommendation(
        id=i, weight=0, popularity=popularity if popularity is not None else 1000 - i,
        poster_path=f"/{i}.jpg", title=f"Film {i}", genres=list(genres), keywords=[],
        credits=[{"person_id": p, "job_id": j} for p, j in people], release_year=year)


CATALOGUE = (
    [movie(i, [35], people=[(DICAPRIO, ACTOR)]) for i in range(1, 9)]          # comédies avec DiCaprio
    + [movie(i, [878], people=[(NOLAN, DIRECTOR)]) for i in range(10, 17)]     # SF de Nolan
    + [movie(i, [35]) for i in range(20, 30)]                                  # autres comédies
    + [movie(i, [28], year=2026) for i in range(40, 48)]                       # nouveautés action
    + [movie(i, [99], year=2026) for i in range(50, 52)]                       # trop peu
    + [movie(i, [28], year=2005) for i in range(60, 68)]                       # action plus ancienne
)


class FakeRecoRepo:
    def get_movie_genres(self):
        return {m.id: set(m.genres) for m in CATALOGUE}

    def find_candidates(self, ids, include_adult=False):
        wanted = set(ids)
        return [m for m in CATALOGUE if m.id in wanted]

    def get_skip_movie_ids(self, user_id):
        return [20]


class FakeTasteRepo:
    def __init__(self, signals):
        self.signals = signals

    def get_user_signals(self, user_id):
        return self.signals


class FakeTaste:
    def __init__(self, profile):
        self.profile = profile

    def build_profile(self, user_id):
        return self.profile


def service(signals, profile=TasteProfile()):
    return HomeThemesService(FakeTaste(profile), FakeTasteRepo(signals), FakeRecoRepo(),
                             today=lambda: date(2026, 12, 31))


PROFILE = TasteProfile(signal_count=3,
                       actors=[WeightedItem(DICAPRIO, "Leonardo DiCaprio", 1.0, 4)],
                       directors=[WeightedItem(NOLAN, "Christopher Nolan", 1.0, 2)])
SIGNALS = {"ratings": {1: 9.0, 10: 8.0}, "favorites": [2], "history": [3], "likes": [], "dislikes": []}


def test_personal_themes_without_seen_or_duplicates():
    themes = service(SIGNALS, PROFILE).get_themes("u1", limit=15)
    by_kind = {t.kind: t for t in themes}
    assert [t.kind for t in themes][0] == "new"
    assert by_kind["actor"].title == "Avec Leonardo DiCaprio"
    assert by_kind["actor"].subtitle == "Vous avez aimé 4 de ses films"
    assert {m.id for m in by_kind["actor"].movies} == {4, 5, 6, 7, 8}          # 1, 2, 3 déjà vus
    assert by_kind["director"].title == "Réalisé par Christopher Nolan"
    assert 10 not in {m.id for m in by_kind["director"].movies}
    assert by_kind["genre"].title == "Comédies à découvrir"
    assert 20 not in {m.id for m in by_kind["genre"].movies}                    # passé en swipe
    ids = [m.id for t in themes for m in t.movies]
    assert len(ids) == len(set(ids))                                            # aucun doublon


def test_cold_start_shows_new_releases_and_popular_genres():
    themes = service({}).get_themes("u2")
    assert [t.kind for t in themes] == ["new", "genre", "genre"]
    assert themes[0].subtitle == "Sorties récentes"
    assert {t.title for t in themes[1:]} == {"Comédies populaires", "Films d'action populaires"}


def test_short_theme_is_hidden():
    themes = service({}).get_themes("u3", limit=15)
    assert all(len(t.movies) >= 5 for t in themes)
    assert not any(t.title.startswith("Documentaires") for t in themes)
