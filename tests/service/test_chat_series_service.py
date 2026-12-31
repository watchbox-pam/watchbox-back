from datetime import date

from domain.models.chat import ChatCriteria
from domain.models.emotion import Emotion
from domain.models.tv_item import TvItem
from service.chat_criteria_service import media_type_of, normalize
from service.chat_series_service import ChatSeriesService
from service.series_recommendation_service import SeriesRecommendationService

COMEDY, CRIME, DRAMA, SCIFI, ANIM, TALK = 35, 80, 18, 10765, 16, 10767
GILLIGAN, CRANSTON = 66633, 17419


def tv(i, genres, year=2015, actors=(), creators=(), keywords=(), pop=50.0, lang="en", seasons=3):
    return TvItem(id=i, name=f"Série {i}", poster_path="/p.jpg", popularity=pop, first_air_year=year,
                  genres=list(genres), actor_ids=list(actors), creator_ids=list(creators),
                  keyword_ids=list(keywords), original_language=lang, number_of_seasons=seasons)


CATALOGUE = [
    tv(1, [CRIME, DRAMA], 2008, actors=[CRANSTON], creators=[GILLIGAN], keywords=[1, 2], pop=90),  # Breaking Bad
    tv(2, [CRIME, DRAMA], 2015, creators=[GILLIGAN], keywords=[1, 2], pop=70),                   # Better Call Saul
    tv(3, [CRIME, DRAMA], 2013, keywords=[2], pop=60),
    tv(4, [CRIME], 2019, lang="fr", pop=40),
    tv(5, [COMEDY], 2005, pop=95),
    tv(6, [COMEDY], 2021, pop=80, seasons=1),
    tv(7, [COMEDY], 2022, pop=30, lang="fr", seasons=2),
    tv(8, [COMEDY, ANIM], 2020, pop=85),
    tv(9, [TALK], 2023, pop=99),
    tv(10, [SCIFI, DRAMA], 2016, pop=88),
    tv(11, [COMEDY], 2018, pop=20),
]


class FakeCatalogue:
    def __init__(self, signals=None):
        self.items = {s.id: s for s in CATALOGUE}
        self.signals = signals or {}

    def get_catalogue(self):
        return self.items

    def get_user_tv_signals(self, user_id):
        return self.signals


class FakeChatRepo:
    def __init__(self, streamable=None, mine=None):
        self.streamable, self.mine = streamable or set(), mine

    def resolve_people(self, names):
        known = {"vince gilligan": (GILLIGAN, "Vince Gilligan")}
        return {n: known[n.lower()] for n in names if n.lower() in known}

    def resolve_tv_titles(self, titles):
        known = {"breaking bad": (1, "Série 1")}
        return {t: known[t.lower()] for t in titles if t.lower() in known}

    def resolve_keywords(self, names):
        return {}

    def get_tv_overviews(self, ids):
        return {}

    def get_streamable_tv_ids(self):
        return self.streamable

    def get_available_tv_ids(self, user_id):
        return (self.mine is not None, self.mine or set())


def run(criteria, signals=None, repo=None):
    catalogue = FakeCatalogue(signals)
    service = ChatSeriesService(catalogue, repo or FakeChatRepo(),
                                emotion_service=SeriesRecommendationService(catalogue, today=lambda: date(2026, 12, 31)))
    return service.recommend("u", "demande", criteria, False, lambda: 1)


def test_detection_serie_ou_film():
    assert media_type_of(normalize("une série drôle"), normalize("une série drôle")) == "tv"
    assert media_type_of(normalize("un film drôle"), normalize("un film drôle")) == "movie"
    assert media_type_of(normalize("une série policière \n plutôt récente"), normalize("plutôt récente")) == "tv"
    assert media_type_of(normalize("une série policière \n et en film ?"), normalize("et en film ?")) == "movie"


def test_rire_comedies_sans_talk_show_ni_trop_d_animation():
    result = run(ChatCriteria(media_type="tv", emotion=Emotion.RIRE))
    ids = [m.id for m in result.movies]
    assert set(ids) <= {5, 6, 7, 8, 11} and 9 not in ids
    assert all(m.media_type == "tv" for m in result.movies)
    assert result.reply.startswith("Voici") and "séries" in result.reply


def test_createur_demande_et_serie_vue_exclue():
    result = run(ChatCriteria(media_type="tv", people=["Vince Gilligan"]), signals={"ratings": {1: 9.0}})
    assert [m.id for m in result.movies] == [2]
    assert "Créée par Vince Gilligan" in result.movies[0].reasons


def test_comme_breaking_bad_exclut_la_reference():
    result = run(ChatCriteria(media_type="tv", similar_to=["Breaking Bad"]))
    ids = [m.id for m in result.movies]
    assert 1 not in ids and ids[0] == 2
    assert any("Dans l'esprit de" in r for r in result.movies[0].reasons)


def test_francaises_et_courtes():
    result = run(ChatCriteria(media_type="tv", original_language="fr"))
    assert {m.id for m in result.movies} == {4, 7}
    result = run(ChatCriteria(media_type="tv", genres=["comedie"], max_runtime=100))
    assert {m.id for m in result.movies} >= {6, 7}


def test_plateformes_puis_streaming():
    repo = FakeChatRepo(streamable={5, 6, 7, 11}, mine={5})
    result = run(ChatCriteria(media_type="tv", genres=["comedie"]), repo=repo)
    assert "plateformes" in result.relaxed
    assert {m.id for m in result.movies} == {5, 6, 7, 11}
