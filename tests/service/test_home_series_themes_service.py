from datetime import date

from domain.models.tv_item import TvItem
from service.home_series_themes_service import HomeSeriesThemesService


def tv(i, genres, year=2015, actors=(), pop=None, poster="/p.jpg"):
    return TvItem(id=i, name=f"Série {i}", poster_path=poster, popularity=pop if pop is not None else 1000 - i,
                  first_air_year=year, genres=list(genres), actor_ids=list(actors))


class FakeCatalogue:
    def __init__(self, items, signals):
        self.items = {s.id: s for s in items}
        self.signals = signals

    def get_catalogue(self):
        return self.items

    def get_user_tv_signals(self, user_id):
        return self.signals


class FakeTaste:
    def get_person_names(self, ids):
        return {i: f"Acteur {i}" for i in ids}


def service(items, signals):
    return HomeSeriesThemesService(FakeCatalogue(items, signals), FakeTaste(), today=lambda: date(2026, 12, 31))


def test_nouvel_utilisateur_nouveautes_et_genres_populaires():
    items = [tv(i, [35], year=2026) for i in range(1, 7)] + [tv(i, [35]) for i in range(10, 16)] \
        + [tv(i, [80]) for i in range(20, 26)] + [tv(i, [10767]) for i in range(30, 36)]
    themes = service(items, {}).get_themes("u")
    assert [t.title for t in themes] == ["Les nouvelles séries", "Comédies populaires", "Séries policières populaires"]
    shown = [m.id for t in themes for m in t.movies]
    assert len(shown) == len(set(shown))
    assert not any(30 <= i < 36 for i in shown)   # talk-shows écartés


def test_acteur_et_genre_prefere_sans_les_series_deja_vues():
    liked = [tv(1, [18], actors=[7]), tv(2, [18], actors=[7])]
    others = [tv(i, [18], actors=[7]) for i in range(10, 16)] + [tv(i, [18]) for i in range(20, 26)]
    themes = service(liked + others, {"ratings": {1: 9.0}, "favorites": [2]}).get_themes("u")
    titles = [t.title for t in themes]
    assert titles[0] == "Avec Acteur 7"
    assert themes[0].subtitle == "Vous avez aimé 2 de ses séries"
    assert "Drames à découvrir" in titles
    shown = {m.id for t in themes for m in t.movies}
    assert not shown & {1, 2}


def test_carrousel_trop_court_masque():
    items = [tv(1, [18], actors=[7])] + [tv(i, [18], actors=[7]) for i in range(10, 13)]
    themes = service(items, {"ratings": {1: 9.0}}).get_themes("u")
    assert themes == []
