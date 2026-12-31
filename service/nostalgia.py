"""Règle commune de l'ambiance « Nostalgie », films et séries.

Nostalgie = une époque lointaine et des titres qui ont marqué :
- sortis il y a au moins 10 ans (plus c'est ancien, mieux c'est, plein effet à 25 ans) ;
- parmi les plus gros succès de ces titres anciens : moitié haute, en popularité TMDB ou
  en succès « dur » (recette pour un film, nombre de votes pour une série) ;
- tous genres confondus.
"""
from typing import Dict, Iterable, Optional, Tuple

NOSTALGIA_MIN_AGE = 10        # ans
NOSTALGIA_FULL_AGE = 25       # au-delà, l'ancienneté compte au maximum
NOSTALGIA_MIN_SUCCESS = 0.5   # moitié haute des titres anciens
NOSTALGIA_EMOTION_WEIGHT = 0.5   # l'ambiance pèse plus que pour les autres émotions (20 %)


def is_old(year: Optional[int], today_year: int) -> bool:
    return bool(year) and today_year - year >= NOSTALGIA_MIN_AGE


def age_fit(year: Optional[int], today_year: int) -> float:
    """0,5 à 10 ans, 1 à 25 ans et plus."""
    if not is_old(year, today_year):
        return 0.0
    age = today_year - year
    span = NOSTALGIA_FULL_AGE - NOSTALGIA_MIN_AGE
    return min(1.0, 0.5 + 0.5 * (age - NOSTALGIA_MIN_AGE) / span)


def success_scores(items: Iterable[Tuple[int, float, Optional[float]]]) -> Dict[int, float]:
    """(id, popularité, recette ou votes) → succès entre 0 et 1 : le meilleur des deux rangs centiles."""
    items = list(items)
    if not items:
        return {}

    def percentiles(values: Dict[int, float]) -> Dict[int, float]:
        ordered = sorted(values, key=values.get)
        last = max(1, len(ordered) - 1)
        return {item_id: (rank / last if len(ordered) > 1 else 1.0) for rank, item_id in enumerate(ordered)}

    by_popularity = percentiles({i: p or 0.0 for i, p, _ in items})
    hard = {i: h for i, _, h in items if h}
    by_hard = percentiles(hard) if hard else {}
    return {i: max(by_popularity[i], by_hard.get(i, 0.0)) for i, _, _ in items}


def nostalgia_score(success: float, year: Optional[int], today_year: int,
                    childhood: Optional[float] = None) -> float:
    score = 0.6 * success + 0.4 * age_fit(year, today_year)
    if childhood is not None:
        score = 0.7 * score + 0.3 * childhood
    return score
