"""Profil de goûts : quels acteurs, réalisateurs, thèmes et époques reviennent dans ce que l'utilisateur aime.

Sert au chat (personnaliser et expliquer les recommandations) ; ne modifie pas l'algorithme existant.
"""
import math
from collections import defaultdict
from typing import Dict, List

from domain.interfaces.repositories.i_recommendation_repository import IRecommendationRepository
from domain.interfaces.repositories.i_taste_profile_repository import ITasteProfileRepository
from domain.interfaces.services.i_taste_profile_service import ITasteProfileService
from domain.models.taste_profile import TasteProfile, WeightedItem

# Poids d'un film selon le signal (une note sur 10 donne (note - 5) / 5, soit -1..+1)
FAVORITE_BONUS = 1.0
HISTORY_WEIGHT = 0.3      # vu sans être noté : léger signal positif
LIKE_WEIGHT = 0.6
DISLIKE_WEIGHT = -0.6
MAX_PREFERENCE = 1.5

ACTOR_JOB_ID = 96
DIRECTOR_JOB_ID = 537
MIN_COUNT = 2             # une personne ou un mot-clé doit revenir dans au moins 2 films aimés
POOL_SIZE = 30            # présélection par poids brut, avant pondération par la rareté

# Mots-clés TMDB techniques ou de format : ils ne disent rien des goûts
KEYWORD_BLOCKLIST = {
    "aftercreditsstinger", "duringcreditsstinger", "3d", "imax", "woman director",
    "female director", "black and white", "short film", "no opening credits",
}


def combine_signals(signals: Dict[str, object]) -> Dict[int, float]:
    """Une préférence par film, entre -1 et MAX_PREFERENCE."""
    prefs: Dict[int, float] = {}
    for movie_id, rating in (signals.get("ratings") or {}).items():
        prefs[movie_id] = (rating - 5) / 5
    for movie_id in signals.get("history") or []:
        prefs.setdefault(movie_id, HISTORY_WEIGHT)
    for movie_id in signals.get("likes") or []:
        prefs.setdefault(movie_id, LIKE_WEIGHT)
    for movie_id in signals.get("dislikes") or []:
        prefs.setdefault(movie_id, DISLIKE_WEIGHT)
    for movie_id in signals.get("favorites") or []:
        prefs[movie_id] = prefs.get(movie_id, 0.0) + FAVORITE_BONUS
    return {movie_id: max(-1.0, min(MAX_PREFERENCE, w)) for movie_id, w in prefs.items() if w != 0}


def _rank(weights: Dict[int, float], counts: Dict[int, int], doc_freq: Dict[int, int], total: int,
          names: Dict[int, str], top_n: int, blocklist: set | None = None) -> List[WeightedItem]:
    """Score = poids personnel x rareté dans le catalogue (IDF), puis normalisation 0..1."""
    scored = []
    for item_id in _pool(weights, counts):
        name = names.get(item_id)
        if not name or (blocklist and name.lower() in blocklist):
            continue
        idf = math.log((total + 1) / (doc_freq.get(item_id, 1) + 1))
        scored.append((item_id, weights[item_id] * idf))
    scored.sort(key=lambda x: (x[1], counts[x[0]]), reverse=True)
    scored = scored[:top_n]
    if not scored:
        return []
    best = scored[0][1]
    return [WeightedItem(id=i, name=names[i], weight=round(score / best, 3), count=counts[i]) for i, score in scored]


def _pool(weights: Dict[int, float], counts: Dict[int, int]) -> List[int]:
    eligible = [(i, w) for i, w in weights.items() if w > 0 and counts.get(i, 0) >= MIN_COUNT]
    eligible.sort(key=lambda x: x[1], reverse=True)
    return [i for i, _ in eligible[:POOL_SIZE]]


class TasteProfileService(ITasteProfileService):
    def __init__(self, repository: ITasteProfileRepository, recommendation_repository: IRecommendationRepository):
        self.repository = repository
        self.recommendation_repository = recommendation_repository

    def build_profile(self, user_id: str, top_n: int = 8) -> TasteProfile:
        prefs = combine_signals(self.repository.get_user_signals(user_id))
        if not prefs:
            return TasteProfile()

        medias = self.recommendation_repository.find_candidates(list(prefs), include_adult=True)

        people_w: Dict[str, Dict[int, float]] = {"actor": defaultdict(float), "director": defaultdict(float)}
        people_n: Dict[str, Dict[int, int]] = {"actor": defaultdict(int), "director": defaultdict(int)}
        kw_w: Dict[int, float] = defaultdict(float)
        kw_n: Dict[int, int] = defaultdict(int)
        decades: Dict[int, float] = defaultdict(float)

        for media in medias:
            w = prefs.get(media.id, 0.0)
            positive = w > 0
            for credit in media.credits:
                role = {ACTOR_JOB_ID: "actor", DIRECTOR_JOB_ID: "director"}.get(credit.get("job_id"))
                if role:
                    people_w[role][credit["person_id"]] += w
                    if positive:
                        people_n[role][credit["person_id"]] += 1
            for keyword_id in media.keywords:
                kw_w[keyword_id] += w
                if positive:
                    kw_n[keyword_id] += 1
            if positive and media.release_year:
                decades[media.release_year // 10 * 10] += w

        actor_pool = _pool(people_w["actor"], people_n["actor"])
        director_pool = _pool(people_w["director"], people_n["director"])
        keyword_pool = _pool(kw_w, kw_n)
        total, person_df, keyword_df = self.repository.get_document_frequencies(
            actor_pool + director_pool, keyword_pool)
        person_names = self.repository.get_person_names(actor_pool + director_pool)
        keyword_names = self.repository.get_keyword_names(keyword_pool)

        max_decade = max(decades.values(), default=0)
        return TasteProfile(
            signal_count=len(prefs),
            actors=_rank(people_w["actor"], people_n["actor"], person_df, total, person_names, top_n),
            directors=_rank(people_w["director"], people_n["director"], person_df, total, person_names, top_n),
            keywords=_rank(kw_w, kw_n, keyword_df, total, keyword_names, top_n, KEYWORD_BLOCKLIST),
            decades={d: round(w / max_decade, 3) for d, w in sorted(decades.items())} if max_decade else {},
        )
