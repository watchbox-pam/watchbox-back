"""Recommandations de séries par émotion (onglet « Pour toi », switch Séries).

Même esprit que les films, sans modèle collaboratif (trop peu de notes de séries) :
score = popularité (log) + goûts (genres et acteurs des séries aimées) + adéquation à l'émotion,
puis un tirage du jour (les résultats changent chaque jour sans être aléatoires à chaque ouverture)
et une diversification par genres.

Nostalgie : séries lancées il y a 10 ans ou plus, parmi les plus gros succès (popularité ou
nombre de votes), tous genres confondus (voir service/nostalgia.py).

TMDB n'a pas les genres Horreur, Thriller ni Romance pour les séries : Frisson s'appuie sur
Mystère et Crime, Romantisme sur les mots-clés romance/amour.
"""
import math
import random
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from typing import Callable, Dict, List, Optional, Set

from domain.models.emotion import Emotion
from domain.models.tv_item import TvItem
from repository.tv_catalogue_repository import TvCatalogueRepository
from service.home_series_themes_service import EXCLUDED_GENRES, combine_tv_signals
from service.nostalgia import (NOSTALGIA_EMOTION_WEIGHT, NOSTALGIA_MIN_SUCCESS, is_old, nostalgia_score,
                               success_scores)

POPULARITY_WEIGHT, TASTE_WEIGHT, EMOTION_WEIGHT = 0.45, 0.35, 0.20
VARIETY_POOL = 60
DIVERSITY_PENALTY = 0.5


@dataclass(frozen=True)
class TvEmotion:
    core: List[int]
    secondary: List[int] = field(default_factory=list)
    excluded: List[int] = field(default_factory=list)


# Genres TMDB séries : 10759 Action & Aventure, 16 Animation, 35 Comédie, 80 Crime, 99 Documentaire,
# 18 Drame, 10751 Familial, 10762 Enfants, 9648 Mystère, 10765 SF & Fantastique, 10768 Guerre & Politique, 37 Western
TV_EMOTIONS: Dict[Emotion, TvEmotion] = {
    Emotion.FRISSON: TvEmotion(core=[9648, 80], secondary=[10765, 18], excluded=[35, 10751, 16, 10762]),
    Emotion.ADRENALINE: TvEmotion(core=[10759], secondary=[80, 10765, 10768, 37], excluded=[99, 10751, 10762]),
    Emotion.EMERVEILLEMENT: TvEmotion(core=[10765], secondary=[16, 10751, 10759], excluded=[80]),
    Emotion.RIRE: TvEmotion(core=[35], secondary=[10751, 16], excluded=[80, 10768, 9648]),
    Emotion.ROMANTISME: TvEmotion(core=[], secondary=[18, 35], excluded=[80, 10768, 10762, 16]),
    Emotion.MELANCOLIE: TvEmotion(core=[18], secondary=[10768], excluded=[35, 10759, 10751, 16, 10762, 80]),
    Emotion.REFLEXION: TvEmotion(core=[99, 10768], secondary=[18, 9648], excluded=[35, 16, 10751, 10762]),
    Emotion.NOSTALGIE: TvEmotion(core=[]),   # par ancienneté et succès, pas par genre
}


class SeriesRecommendationService:
    def __init__(self, catalogue_repository: TvCatalogueRepository, today: Callable[[], date] = date.today):
        self.catalogue_repository = catalogue_repository
        self.today = today
        self._success: Dict[int, float] = {}

    def get_recommendations(self, emotion: Emotion, user_id: str, limit: int = 10,
                            exclude_ids: Optional[List[int]] = None, include_adult: bool = False) -> List[dict]:
        catalogue = self.catalogue_repository.get_catalogue()
        signals = self.catalogue_repository.get_user_tv_signals(user_id)
        prefs = combine_tv_signals(signals)
        excluded = set(prefs) | set(signals.get("watching") or []) | set(exclude_ids or [])
        self.prepare(emotion, catalogue)

        candidates = [s for s in catalogue.values()
                      if s.id not in excluded and s.poster_path and (include_adult or not s.adult)
                      and not EXCLUDED_GENRES & set(s.genres) and self.matches(s, emotion)]
        if not candidates:
            return []

        genre_taste, actor_taste = _tastes(prefs, catalogue)
        max_pop = max(math.log1p(s.popularity) for s in candidates) or 1.0
        scored = []
        for s in candidates:
            taste = _taste_score(s, genre_taste, actor_taste)
            if emotion == Emotion.NOSTALGIE:   # l'ambiance (succès, ancienneté) pèse plus
                score = (1 - NOSTALGIA_EMOTION_WEIGHT) * (0.4 * math.log1p(s.popularity) / max_pop + 0.6 * taste) \
                    + NOSTALGIA_EMOTION_WEIGHT * self.emotion_score(s, emotion)
            else:
                score = (POPULARITY_WEIGHT * math.log1p(s.popularity) / max_pop
                         + TASTE_WEIGHT * taste + EMOTION_WEIGHT * self.emotion_score(s, emotion))
            scored.append((s, score))
        scored.sort(key=lambda x: x[1], reverse=True)

        picked = _daily_pick(scored[:max(VARIETY_POOL, limit * 3)], limit,
                             f"{user_id}:tv:{emotion.value}:{self.today().isoformat()}")
        return [{"id": s.id, "title": s.name, "poster_path": s.poster_path}
                for s in _diversify(picked, limit)]

    # ------------------------------------------------------------ émotions
    def prepare(self, emotion: Emotion, catalogue: Dict[int, TvItem]) -> None:
        """Nostalgie : calcule le succès des séries anciennes (à appeler avant matches / emotion_score)."""
        if emotion == Emotion.NOSTALGIE:
            year = self.today().year
            self._success = success_scores((s.id, s.popularity, s.vote_count) for s in catalogue.values()
                                           if is_old(s.first_air_year, year) and not EXCLUDED_GENRES & set(s.genres))

    def matches(self, series: TvItem, emotion: Emotion) -> bool:
        rule = TV_EMOTIONS[emotion]
        genres = set(series.genres)
        if genres & set(rule.excluded):
            return False
        if emotion == Emotion.ROMANTISME:
            return series.romance
        if emotion == Emotion.NOSTALGIE:
            return self._success.get(series.id, 0.0) >= NOSTALGIA_MIN_SUCCESS
        return bool(genres & set(rule.core))

    def emotion_score(self, series: TvItem, emotion: Emotion) -> float:
        if emotion == Emotion.NOSTALGIE:
            return nostalgia_score(self._success.get(series.id, 0.0), series.first_air_year, self.today().year)
        rule = TV_EMOTIONS[emotion]
        genres = set(series.genres)
        score = 0.6 * min(1, len(genres & set(rule.core))) + 0.4 * min(1, len(genres & set(rule.secondary)))
        if emotion == Emotion.ROMANTISME:
            score = 0.6 + 0.4 * min(1, len(genres & set(rule.secondary)))
        return score


def _tastes(prefs: Dict[int, float], catalogue: Dict[int, TvItem]):
    genres: Dict[int, float] = defaultdict(float)
    actors: Dict[int, float] = defaultdict(float)
    for tv_id, weight in prefs.items():
        series = catalogue.get(tv_id)
        if not series:
            continue
        for g in series.genres:
            genres[g] += weight
        for a in series.actor_ids:
            actors[a] += weight
    top_genre = max((w for w in genres.values() if w > 0), default=0) or 1.0
    return ({g: w / top_genre for g, w in genres.items()},
            {a: w for a, w in actors.items() if w > 0})


def _taste_score(series: TvItem, genre_taste: Dict[int, float], actor_taste: Dict[int, float]) -> float:
    if not genre_taste:
        return 0.0
    genre = max((genre_taste.get(g, 0.0) for g in series.genres), default=0.0)
    actor = min(1.0, sum(actor_taste.get(a, 0.0) for a in series.actor_ids) / 2)
    return max(-1.0, min(1.0, 0.75 * genre + 0.25 * actor))


def _daily_pick(scored: List[tuple], limit: int, seed: str) -> List[tuple]:
    rng = random.Random(seed)
    floor = min(score for _, score in scored)
    drawn = sorted(scored, key=lambda x: rng.random() ** (1 / max(x[1] - floor + 0.05, 1e-6) ** 2), reverse=True)
    return drawn[:limit * 2]


def _diversify(scored: List[tuple], limit: int) -> List[TvItem]:
    selected: List[TvItem] = []
    remaining = list(scored)
    while remaining and len(selected) < limit:
        def adjusted(item):
            series, score = item
            if not selected:
                return score
            overlap = max(_jaccard(set(series.genres), set(s.genres)) for s in selected)
            return score * (1 - DIVERSITY_PENALTY * overlap)
        best = max(remaining, key=adjusted)
        selected.append(best[0])
        remaining.remove(best)
    return selected


def _jaccard(a: Set[int], b: Set[int]) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0
