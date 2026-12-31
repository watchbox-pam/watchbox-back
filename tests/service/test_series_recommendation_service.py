from datetime import date

from domain.models.emotion import Emotion
from domain.models.tv_item import TvItem
from service.series_recommendation_service import SeriesRecommendationService


def tv(i, genres, year=2018, actors=(), pop=100.0, romance=False, votes=0):
    return TvItem(id=i, name=f"Série {i}", poster_path="/p.jpg", popularity=pop, first_air_year=year,
                  genres=list(genres), actor_ids=list(actors), romance=romance, vote_count=votes)


class FakeCatalogue:
    def __init__(self, items, signals=None):
        self.items = {s.id: s for s in items}
        self.signals = signals or {}

    def get_catalogue(self):
        return self.items

    def get_user_tv_signals(self, user_id):
        return self.signals


def service(items, signals=None):
    return SeriesRecommendationService(FakeCatalogue(items, signals), today=lambda: date(2026, 12, 31))


def test_rire_ne_garde_que_les_comedies_sans_policier():
    items = [tv(1, [35]), tv(2, [35, 80]), tv(3, [18]), tv(4, [35, 10751]), tv(5, [35, 10767])]
    ids = {s["id"] for s in service(items).get_recommendations(Emotion.RIRE, "u")}
    assert ids == {1, 4}


def test_romantisme_par_mot_cle():
    items = [tv(1, [18], romance=True), tv(2, [18])]
    assert [s["id"] for s in service(items).get_recommendations(Emotion.ROMANTISME, "u")] == [1]


def test_nostalgie_anciennes_et_gros_succes_tous_genres():
    items = [tv(1, [80], year=1998, pop=50, votes=9000),   # ancien, gros succès, policier : gardé
             tv(2, [18], year=2005, pop=40, votes=5000),   # ancien, succès : gardé
             tv(3, [35], year=2003, pop=1, votes=10),      # ancien mais confidentiel : écarté
             tv(4, [35], year=2008, pop=2, votes=20),      # idem
             tv(5, [35], year=2022, pop=90, votes=9000)]   # gros succès mais récent : écarté
    ids = [s["id"] for s in service(items).get_recommendations(Emotion.NOSTALGIE, "u")]
    assert set(ids) == {1, 2}


def test_exclut_les_series_vues_et_exclude_ids_et_respecte_limit():
    items = [tv(i, [10765]) for i in range(1, 30)]
    result = service(items, {"ratings": {1: 8.0}, "watching": [2]}).get_recommendations(
        Emotion.EMERVEILLEMENT, "u", limit=5, exclude_ids=[3])
    ids = [s["id"] for s in result]
    assert len(ids) == 5 and not {1, 2, 3} & set(ids)
    assert result[0]["title"].startswith("Série ")


def test_les_gouts_remontent_les_series_proches():
    liked = tv(1, [10759, 10765], actors=[7])
    close = [tv(i, [10759, 10765], actors=[7], pop=10.0) for i in range(10, 13)]
    far = [tv(i, [10759, 37], pop=10.0) for i in range(20, 60)]
    result = service([liked] + close + far, {"favorites": [1], "ratings": {1: 9.0}}).get_recommendations(
        Emotion.ADRENALINE, "u", limit=10)
    assert {10, 11, 12} & {s["id"] for s in result}
