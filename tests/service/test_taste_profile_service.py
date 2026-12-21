from domain.models.movie_recommendation import MovieRecommendation
from service.taste_profile_service import TasteProfileService, combine_signals

PITT, NORTON, FREEMAN, FINCHER, SCORSESE = 287, 819, 192, 7467, 1032
STINGER, HEIST, SERIAL_KILLER = 179430, 10, 11


def movie(movie_id, year, credits, keywords=()):
    return MovieRecommendation(
        id=movie_id, weight=0, popularity=1, poster_path="", title=f"Film {movie_id}",
        genres=[18], keywords=list(keywords), release_year=year,
        credits=[{"person_id": p, "job_id": j} for p, j in credits],
    )


MOVIES = {
    1: movie(1, 1999, [(PITT, 96), (NORTON, 96), (FREEMAN, 96), (FINCHER, 537)], [HEIST, STINGER]),
    2: movie(2, 1995, [(PITT, 96), (FREEMAN, 96), (FINCHER, 537)], [HEIST, SERIAL_KILLER, STINGER]),
    3: movie(3, 2019, [(PITT, 96), (FREEMAN, 96)], [SERIAL_KILLER]),
    4: movie(4, 2006, [(SCORSESE, 537)]),                                  # détesté
}
NAMES = {PITT: "Brad Pitt", NORTON: "Edward Norton", FREEMAN: "Morgan Freeman",
         FINCHER: "David Fincher", SCORSESE: "Martin Scorsese"}
KEYWORDS = {STINGER: "aftercreditsstinger", HEIST: "heist", SERIAL_KILLER: "serial killer"}
# Morgan Freeman joue dans énormément de films du catalogue : il doit compter moins que Brad Pitt
PERSON_DF = {PITT: 20, FREEMAN: 300, NORTON: 15, FINCHER: 10}


class FakeTasteRepo:
    def __init__(self, signals):
        self.signals = signals

    def get_user_signals(self, user_id):
        return self.signals

    def get_person_names(self, ids):
        return {i: NAMES[i] for i in ids if i in NAMES}

    def get_keyword_names(self, ids):
        return {i: KEYWORDS[i] for i in ids if i in KEYWORDS}

    def get_document_frequencies(self, person_ids, keyword_ids):
        return 5000, {i: PERSON_DF.get(i, 5) for i in person_ids}, {i: 50 for i in keyword_ids}


class FakeRecoRepo:
    def find_candidates(self, movie_ids, include_adult=False):
        return [MOVIES[i] for i in movie_ids if i in MOVIES]


SIGNALS = {"ratings": {1: 10.0, 2: 9.0, 4: 1.0}, "favorites": [], "history": [3], "likes": [], "dislikes": []}


def build(signals=SIGNALS):
    return TasteProfileService(FakeTasteRepo(signals), FakeRecoRepo()).build_profile("u1")


def test_combine_signals():
    prefs = combine_signals({"ratings": {1: 9.0, 4: 2.0}, "favorites": [1, 2], "history": [3],
                             "likes": [3], "dislikes": [5]})
    assert prefs[1] == 1.5            # (9-5)/5 + 1 favori, plafonné
    assert prefs[2] == 1.0            # favori seul
    assert prefs[3] == 0.3            # vu (le like ne remplace pas)
    assert prefs[4] == -0.6
    assert prefs[5] == -0.6


def test_rare_people_rank_above_ubiquitous_ones():
    profile = build()
    assert [a.name for a in profile.actors] == ["Brad Pitt", "Morgan Freeman"]   # Norton : un seul film
    assert profile.actors[0].weight == 1.0 and profile.actors[1].weight < 1.0
    assert profile.actors[0].count == 3


def test_disliked_director_is_excluded():
    assert [d.name for d in build().directors] == ["David Fincher"]


def test_technical_keywords_are_ignored():
    assert {k.name for k in build().keywords} == {"heist", "serial killer"}


def test_decades_only_count_liked_movies():
    profile = build()
    assert profile.decades[1990] == 1.0 and 2000 not in profile.decades


def test_empty_history_gives_empty_profile():
    profile = build({"ratings": {}, "favorites": [], "history": [], "likes": [], "dislikes": []})
    assert profile.signal_count == 0 and profile.actors == []
