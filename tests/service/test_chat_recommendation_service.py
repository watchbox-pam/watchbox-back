import pytest

import service.chat_recommendation_service as module
from domain.models.chat import ChatCriteria
from domain.models.emotion import Emotion
from domain.models.movie_recommendation import MovieRecommendation
from domain.models.taste_profile import TasteProfile, WeightedItem
from service.chat_quota import ChatQuota
from service.chat_recommendation_service import ChatRecommendationService, OFF_TOPIC_REPLY

HORROR, THRILLER, MYSTERY, COMEDY, DRAMA, CRIME, HISTORY, DOC = 27, 53, 9648, 35, 18, 80, 36, 99
NOLAN, FINCHER, SCORSESE, PITT, DICAPRIO = 525, 7467, 1032, 287, 6193
HEIST, TIME_TRAVEL = 10051, 4379


def movie(movie_id, year, genres, credits=(), keywords=(), popularity=10.0):
    return MovieRecommendation(
        id=movie_id, weight=0, popularity=popularity, poster_path=f"/{movie_id}.jpg", title=f"Film {chr(97 + movie_id % 26)}{chr(97 + movie_id // 26)}",
        genres=list(genres), keywords=list(keywords), release_year=year,
        credits=[{"person_id": p, "job_id": j} for p, j in credits],
    )


CATALOGUE = [
    movie(1, 1995, [THRILLER, MYSTERY], [(FINCHER, 537), (PITT, 96)], popularity=60),     # Se7en-like
    movie(2, 1996, [HORROR], [], popularity=50),
    movie(3, 1999, [THRILLER, MYSTERY], [(FINCHER, 537)], popularity=30),
    movie(4, 1993, [MYSTERY, THRILLER], [], popularity=20),
    movie(5, 2014, [DRAMA], [(NOLAN, 537)], [TIME_TRAVEL], popularity=90),                  # Interstellar-like
    movie(6, 2010, [DRAMA, THRILLER], [(NOLAN, 537), (DICAPRIO, 96)], [TIME_TRAVEL], popularity=80),
    movie(7, 2006, [CRIME, DRAMA], [(SCORSESE, 537), (DICAPRIO, 96)], [HEIST], popularity=70),
    movie(8, 1990, [CRIME, DRAMA], [(SCORSESE, 537)], [HEIST], popularity=40),
    movie(9, 2001, [COMEDY, CRIME], [(PITT, 96)], [HEIST], popularity=65),
    movie(10, 2020, [DRAMA], [(NOLAN, 537)], [TIME_TRAVEL], popularity=55),
    movie(11, 1997, [DRAMA, HISTORY], [(PITT, 96)], popularity=95),                         # drame historique
    movie(12, 2008, [DOC], [(SCORSESE, 537)], popularity=5),                                # documentaire
]
BY_ID = {m.id: m for m in CATALOGUE}
RUNTIMES = {1: 127, 2: 95, 3: 139, 4: 98, 5: 169, 6: 148, 7: 151, 8: 146, 9: 116, 10: 150, 11: 155, 12: 122}


class FakeCriteria:
    def __init__(self, criteria):
        self.criteria = criteria

    def extract(self, message, history=None):
        return self.criteria


class FakeTaste:
    def __init__(self, profile=None):
        self.profile = profile or TasteProfile()

    def build_profile(self, user_id, top_n=8):
        return self.profile


class FakeTasteRepo:
    def __init__(self, seen=()):
        self.seen = list(seen)

    def get_user_signals(self, user_id):
        return {"ratings": {}, "favorites": [], "history": self.seen, "likes": [], "dislikes": []}

    def get_person_names(self, ids):
        names = {NOLAN: "Christopher Nolan", FINCHER: "David Fincher", SCORSESE: "Martin Scorsese"}
        return {i: names[i] for i in ids if i in names}


class FakeChatRepo:
    def __init__(self, providers=None, streamable=None):
        self.providers = providers
        self.streamable = streamable   # None = tout le catalogue est en streaming

    def get_streamable_movie_ids(self):
        return set(self.streamable) if self.streamable is not None else set(BY_ID) | set(range(100, 500))

    def resolve_people(self, names):
        known = {"Martin Scorsese": (SCORSESE, "Martin Scorsese"), "Christopher Nolan": (NOLAN, "Christopher Nolan")}
        return {n: known[n] for n in names if n in known}

    def resolve_titles(self, titles):
        return {t: (5, "Film 5") for t in titles if t == "Interstellar"}

    def resolve_keywords(self, names):
        known = {"heist": HEIST, "time travel": TIME_TRAVEL}
        return {n: known[n] for n in names if n in known}

    def get_runtimes(self, ids):
        return {i: RUNTIMES[i] for i in ids if i in RUNTIMES}

    def get_original_languages(self):
        return {i: ("fr" if i in (4, 9) else "en") for i in BY_ID}

    def get_overviews(self, ids):
        return {i: f"Résumé {i}" for i in ids}

    def get_available_movie_ids(self, user_id):
        return (self.providers is not None, set(self.providers or []))


class FakeRecoRepo:
    def get_movie_genres(self):
        return {m.id: set(m.genres) for m in CATALOGUE}

    def find_candidates(self, ids, include_adult=False):
        return [BY_ID[i] for i in ids]


@pytest.fixture(autouse=True)
def clear_cache():
    module._catalogue_cache.clear()


def recommend(criteria, seen=(), providers=None, profile=None, streamable=None):
    service = ChatRecommendationService(FakeCriteria(criteria), FakeTaste(profile), FakeTasteRepo(seen),
                                        FakeChatRepo(providers, streamable), FakeRecoRepo(), ml_provider=lambda: None)
    return service.recommend("u1", "demande")


def ids(response):
    return [m.id for m in response.movies]


def test_off_topic_returns_polite_reply_without_movies():
    response = recommend(ChatCriteria(off_topic=True))
    assert response.reply == OFF_TOPIC_REPLY and response.movies == []


def test_soft_scary_nineties_excludes_horror_seen_and_out_of_range():
    criteria = ChatCriteria(emotion=Emotion.FRISSON, intensity="douce", year_min=1990, year_max=1999)
    response = recommend(criteria, seen=[3])
    assert set(ids(response)) <= {1, 2, 4}
    assert 3 not in ids(response)
    assert ids(response)[-1] == 2                        # le film d'horreur passe en dernier (intensité douce)
    assert "sans être trop effrayants" in response.reply and "années 90" in response.reply


def test_requested_director_is_a_hard_filter_and_explained():
    response = recommend(ChatCriteria(people=["Martin Scorsese"]))
    assert set(ids(response)) == {7, 8}
    assert all("Réalisé par Martin Scorsese" in m.reasons for m in response.movies)
    assert "autour de Martin Scorsese" in response.reply


def test_unknown_person_is_reported():
    response = recommend(ChatCriteria(people=["Inconnu Total"]))
    assert "Je n'ai pas trouvé Inconnu Total" in response.reply


def test_similar_to_excludes_the_anchor_and_ranks_similar_first():
    response = recommend(ChatCriteria(similar_to=["Interstellar"]))
    assert 5 not in ids(response)
    assert ids(response)[0] in {6, 10}
    assert any(r.startswith("Dans l'esprit de") for r in response.movies[0].reasons)


def test_runtime_filter():
    response = recommend(ChatCriteria(max_runtime=120))
    assert set(ids(response)) == {2, 4, 9}


def test_scary_request_requires_core_genres():
    response = recommend(ChatCriteria(emotion=Emotion.FRISSON, year_min=1990, year_max=1999))
    assert 11 not in ids(response)            # drame historique : pas un film qui fait peur


def test_documentaries_only_when_asked():
    assert 12 not in ids(recommend(ChatCriteria(people=["Martin Scorsese"])))
    assert ids(recommend(ChatCriteria(genres=["documentaire"]))) == [12]


def test_shorter_than_reference_movie():
    response = recommend(ChatCriteria(similar_to=["Interstellar"], shorter=True))
    assert all(RUNTIMES[i] <= 169 - 15 for i in ids(response))
    assert "de moins de 2 h 34" in response.reply


def test_reply_uses_elision():
    response = recommend(ChatCriteria(similar_to=["Interstellar"]))
    assert "dans l'esprit d'Film 5" not in response.reply   # titre de test commençant par une consonne
    from service.chat_recommendation_service import de
    assert de("Interstellar") == "d'Interstellar" and de("Memento") == "de Memento"


def test_same_profile_reason_is_not_repeated_on_every_movie():
    profile = TasteProfile(signal_count=10, actors=[WeightedItem(id=PITT, name="Brad Pitt", weight=1.0, count=9)])
    service = ChatRecommendationService(FakeCriteria(ChatCriteria()), FakeTaste(profile), FakeTasteRepo(),
                                        FakeChatRepo(), FakeRecoRepo(), ml_provider=lambda: None)
    used = {}
    reasons = [service._reasons(BY_ID[i], module._Context(criteria=ChatCriteria(), profile=profile), None, used)
               for i in (1, 9, 11)]
    flat = [r for rs in reasons for r in rs]
    assert flat.count("Avec Brad Pitt (9 de tes films aimés)") == 1
    assert flat.count("Encore Brad Pitt, une valeur sûre pour toi") == 1
    assert not any("Brad Pitt" in r for r in reasons[2])          # pas une troisième fois


def test_theme_filter_and_one_movie_per_director():
    response = recommend(ChatCriteria(themes=["heist"]))
    assert set(ids(response)) <= {7, 8, 9}
    directors = [d for m in response.movies for c in BY_ID[m.id].credits if c["job_id"] == 537 for d in [c["person_id"]]]
    assert len(directors) == len(set(directors))
    assert response.movies[0].reasons


def test_platforms_are_relaxed_when_too_few_results():
    response = recommend(ChatCriteria(on_my_platforms=True, themes=["heist"]), providers=[7])
    assert "plateformes" in response.relaxed
    assert "pas trouvé assez sur tes plateformes" in response.reply
    assert "dispos ailleurs en streaming" in response.reply


def test_platform_filter_when_enough_results():
    response = recommend(ChatCriteria(on_my_platforms=True), providers=[1, 2, 4, 9])
    assert set(ids(response)) <= {1, 2, 4, 9} and response.relaxed == []
    assert all("Disponible sur tes plateformes" in m.reasons for m in response.movies)


def test_no_providers_selected_is_reported():
    response = recommend(ChatCriteria(on_my_platforms=True), providers=None)
    assert "Choisis tes plateformes" in response.reply


def test_profile_affinity_promotes_favorite_director():
    profile = TasteProfile(signal_count=10, directors=[WeightedItem(id=NOLAN, name="Christopher Nolan", weight=1.0, count=5)])
    response = recommend(ChatCriteria(novelty="familier"), profile=profile)
    assert BY_ID[ids(response)[0]].credits[0]["person_id"] == NOLAN
    assert "De Christopher Nolan (5 de tes films aimés)" in response.movies[0].reasons


def test_nothing_found():
    response = recommend(ChatCriteria(year_min=1950, year_max=1959))
    assert response.movies == [] and "aucun film" in response.reply


def test_quota():
    quota = ChatQuota(daily_limit=2)
    assert quota.consume("u1") and quota.consume("u1")
    assert not quota.consume("u1")
    assert quota.consume("u2")
    assert quota.remaining("u1") == 0


def test_franchise_key():
    from service.chat_recommendation_service import franchise_key
    keys = {franchise_key(t) for t in ("Step Up", "Step Up 2: The Streets", "Step Up Revolution")}
    assert keys == {"step up"}
    assert franchise_key("The Italian Job") != franchise_key("The Bone Collector")


def test_one_movie_per_franchise(monkeypatch):
    saga = [movie(100 + i, 2006 + i, [DRAMA], [(1000 + i, 537)], popularity=50 - i) for i in range(3)]
    for m, title in zip(saga, ("Step Up", "Step Up 2: The Streets", "Step Up Revolution")):
        m.title = title
    catalogue = saga + [movie(200, 2010, [DRAMA], [(2000, 537)], popularity=1)]
    monkeypatch.setattr(FakeRecoRepo, "get_movie_genres", lambda self: {m.id: set(m.genres) for m in catalogue})
    monkeypatch.setattr(FakeRecoRepo, "find_candidates", lambda self, ids, include_adult=False: catalogue)
    response = recommend(ChatCriteria())
    assert [m.title for m in response.movies].count("Step Up") + \
        sum(m.title.startswith("Step Up ") for m in response.movies) == 1


def test_fallback_reason_from_emotion():
    response = recommend(ChatCriteria(emotion=Emotion.FRISSON))
    assert all(m.reasons for m in response.movies)


def test_description_avoids_the_requested_genre_and_varies():
    response = recommend(ChatCriteria(emotion=Emotion.FRISSON, year_min=1990, year_max=1999))
    reasons = [r for m in response.movies for r in m.reasons]
    assert not any(r.startswith(("Thriller", "Film à suspense")) for r in reasons)   # genres déjà demandés
    assert "Un film de David Fincher" in reasons
    assert len(set(reasons)) == len(reasons)


def test_description_templates_alternate_and_agree_in_gender():
    ctx = module._Context(criteria=ChatCriteria(), profile=TasteProfile(), person_names={1: "Jean Dupont", 2: "Ana Lima"})
    used = {}
    first = ChatRecommendationService._describe(movie(50, 2000, [COMEDY], [(1, 537)]), ctx, {1}, used)
    second = ChatRecommendationService._describe(movie(51, 2001, [COMEDY], [(2, 537)]), ctx, {2}, used)
    assert first == "Comédie de Jean Dupont"
    assert second == "Une comédie signée Ana Lima"


def test_combined_request_keeps_the_subject_and_ranks_by_emotion():
    # Un seul film « braquage » est une comédie : on garde le thème et on classe la comédie en premier
    response = recommend(ChatCriteria(themes=["heist"], emotion=Emotion.RIRE))
    assert "émotion" in response.relaxed
    assert set(ids(response)) <= {7, 8, 9}
    assert ids(response)[0] == 9
    assert "Peu de films combinent tout ça" in response.reply


def test_original_language_filter():
    response = recommend(ChatCriteria(original_language="fr"))
    assert set(ids(response)) == {4, 9}
    assert "français" in response.reply


def _catalogue_with_animation(monkeypatch, n_animated, n_live):
    animated = [movie(300 + i, 2005, [16, 10751], [(3000 + i, 537)], popularity=90 - i) for i in range(n_animated)]
    live = [movie(400 + i, 2005, [10751, COMEDY], [(4000 + i, 537)], popularity=10 - i) for i in range(n_live)]
    for i, m in enumerate(animated + live):
        m.title = f"Titre {chr(97 + i)}{chr(98 + i)}"
    catalogue = animated + live
    monkeypatch.setattr(FakeRecoRepo, "get_movie_genres", lambda self: {m.id: set(m.genres) for m in catalogue})
    monkeypatch.setattr(FakeRecoRepo, "find_candidates", lambda self, ids, include_adult=False: catalogue)


def test_animation_is_mixed_with_live_action(monkeypatch):
    _catalogue_with_animation(monkeypatch, n_animated=6, n_live=6)
    response = recommend(ChatCriteria(genres=["familial"]))
    animated = [m for m in response.movies if 300 <= m.id < 400]   # ids 300+ : films d'animation
    assert len(animated) == 2 and len(response.movies) == 5


def test_animation_completes_when_not_enough_live_action(monkeypatch):
    _catalogue_with_animation(monkeypatch, n_animated=6, n_live=1)
    response = recommend(ChatCriteria(genres=["familial"]))
    assert len(response.movies) == 5


def test_explicit_animation_request_is_not_limited(monkeypatch):
    _catalogue_with_animation(monkeypatch, n_animated=6, n_live=6)
    response = recommend(ChatCriteria(genres=["animation"]))
    assert all(300 <= m.id < 400 for m in response.movies)


def test_no_animation_request(monkeypatch):
    _catalogue_with_animation(monkeypatch, n_animated=6, n_live=6)
    response = recommend(ChatCriteria(genres=["familial"], no_animation=True))
    assert all(400 <= m.id < 500 for m in response.movies)


def test_emotion_is_relaxed_when_it_leaves_too_few_movies():
    # Aucune comédie des années 90 dans le catalogue de test : on garde l'époque, l'émotion devient un classement
    response = recommend(ChatCriteria(emotion=Emotion.RIRE, year_min=1990, year_max=1999))
    assert "émotion" in response.relaxed
    assert len(response.movies) >= 3
    assert all(1990 <= BY_ID[m.id].release_year <= 1999 for m in response.movies)


def test_platforms_apply_by_default_when_the_user_has_some():
    response = recommend(ChatCriteria(), providers=[1, 2, 4, 9])
    assert set(ids(response)) <= {1, 2, 4, 9}
    assert "dispos sur tes plateformes" in response.reply


def test_without_platforms_only_streamable_movies():
    response = recommend(ChatCriteria(), streamable=[1, 2, 3, 4])
    assert set(ids(response)) <= {1, 2, 3, 4}
    assert "disponibles en streaming" in response.reply


def test_cinema_only_movies_as_last_resort():
    response = recommend(ChatCriteria(themes=["heist"]), streamable=[1])
    assert "streaming" in response.relaxed
    assert "pas encore disponibles en streaming" in response.reply


def test_in_cinema_disables_the_streaming_filter():
    response = recommend(ChatCriteria(in_cinema=True), streamable=[1])
    assert len(response.movies) == 5 and response.relaxed == []


def test_popular_request_ranks_by_popularity():
    response = recommend(ChatCriteria(popular=True))
    popularity = [BY_ID[i].popularity for i in ids(response)]
    assert popularity[0] == max(m.popularity for m in CATALOGUE)   # le plus populaire en premier


def test_request_without_any_criterion_is_flagged():
    response = recommend(ChatCriteria(themes=["inconnu total"]))
    assert "Je n'ai pas reconnu de critère précis" in response.reply


def test_request_with_criteria_is_not_flagged():
    response = recommend(ChatCriteria(emotion=Emotion.FRISSON))
    assert "Je n'ai pas reconnu" not in response.reply


def test_no_availability_data_means_no_filter():
    response = recommend(ChatCriteria(on_my_platforms=True), providers=[1], streamable=[])
    assert len(response.movies) == 5 and response.relaxed == []
    assert "Je ne peux pas encore vérifier la disponibilité" in response.reply
    assert "dispos sur tes plateformes" not in response.reply


def test_exclude_french_movies():
    response = recommend(ChatCriteria(exclude_language="fr"))
    assert not {4, 9} & set(ids(response))
    assert "étrangers" in response.reply


class FakeRerank:
    enabled = True

    def __init__(self, choose):
        self.choose, self.seen = choose, []

    def rerank(self, message, candidates, count):
        self.seen = [c.id for c in candidates]
        return self.choose(self.seen)


def recommend_reranked(criteria, choose):
    rerank = FakeRerank(choose)
    service = ChatRecommendationService(FakeCriteria(criteria), FakeTaste(None), FakeTasteRepo(()),
                                        FakeChatRepo(), FakeRecoRepo(), ml_provider=lambda: None, rerank_service=rerank)
    return service.recommend("u1", "demande"), rerank


def test_rerank_uses_llm_choice_and_reason_first():
    response, rerank = recommend_reranked(ChatCriteria(), lambda seen: [(i, f"Raison LLM {i}") for i in seen[-5:]])
    assert len(rerank.seen) > 5
    assert ids(response) == rerank.seen[-5:]
    assert response.reranked and all(m.reasons[0].startswith("Raison LLM") for m in response.movies)


def test_rerank_fallback_keeps_backend_ranking():
    plain = recommend(ChatCriteria())
    response, _ = recommend_reranked(ChatCriteria(), lambda seen: None)
    assert ids(response) == ids(plain) and not response.reranked


def test_rerank_partial_choice_is_completed():
    response, rerank = recommend_reranked(ChatCriteria(), lambda seen: [(seen[-1], "a"), (seen[-2], "b"), (seen[-3], "c")])
    assert len(response.movies) == 5 and ids(response)[:3] == [rerank.seen[-1], rerank.seen[-2], rerank.seen[-3]]


def test_recent_widens_years_when_catalogue_has_too_few():
    newest = max(m.release_year for m in CATALOGUE if m.release_year)
    strict = recommend(ChatCriteria(year_min=newest + 1))
    assert strict.movies == []
    widened = recommend(ChatCriteria(year_min=newest + 1, recent=True))
    assert widened.movies and "récent" in widened.relaxed and "remonté un peu le temps" in widened.reply
