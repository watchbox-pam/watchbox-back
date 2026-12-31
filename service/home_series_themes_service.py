"""Carrousels thématiques de l'accueil, côté séries (même principe que HomeThemesService pour les films).

- « Les nouvelles séries » : lancées cette année ou l'an dernier, populaires, ses genres préférés d'abord ;
- « Avec {acteur} » : l'acteur qui revient le plus dans les séries qu'il aime (notées, favorites,
  dans l'historique ou en cours de visionnage) ;
- « {Genre} à découvrir » : ses deux genres préférés (nouvel utilisateur : comédies et séries policières).

Les séries déjà notées, favorites, dans l'historique ou commencées sont écartées, ainsi que les
talk-shows, la téléréalité, les infos et les soaps. Aucune série n'apparaît dans deux carrousels.
"""
from collections import defaultdict
from datetime import date
from typing import Callable, Dict, Iterable, List, Optional, Set

from domain.interfaces.repositories.i_taste_profile_repository import ITasteProfileRepository
from domain.models.home_theme import HomeTheme, HomeThemeMovie
from domain.models.tv_item import TvItem
from repository.tv_catalogue_repository import TvCatalogueRepository

MIN_SERIES = 5
ACTORS_TRIED = 8          # les acteurs de séries en ont peu d'autres dans le catalogue : on en essaie plus
NEW_RELEASE_YEARS = 1
FAVORITE_GENRES_SHOWN = 2
COLD_START_GENRES = [35, 80]
EXCLUDED_GENRES = {10763, 10764, 10766, 10767}   # infos, téléréalité, soap, talk-show

HISTORY_WEIGHT, WATCHING_WEIGHT, FAVORITE_BONUS = 0.5, 0.6, 0.5

GENRE_TITLES = {
    10759: "Séries d'action", 16: "Séries d'animation", 35: "Comédies", 80: "Séries policières",
    99: "Docuséries", 18: "Drames", 10751: "Séries familiales", 10762: "Séries pour enfants",
    9648: "Séries à suspense", 10765: "Séries de science-fiction et fantastique",
    10768: "Séries de guerre et politiques", 37: "Westerns",
}


class HomeSeriesThemesService:
    def __init__(self, catalogue_repository: TvCatalogueRepository, taste_repository: ITasteProfileRepository,
                 today: Callable[[], date] = date.today):
        self.catalogue_repository = catalogue_repository
        self.taste_repository = taste_repository
        self.today = today

    def get_themes(self, user_id: str, limit: int = 15, include_adult: bool = False) -> List[HomeTheme]:
        catalogue = self.catalogue_repository.get_catalogue()
        signals = self.catalogue_repository.get_user_tv_signals(user_id)
        prefs = combine_tv_signals(signals)
        seen = set(prefs) | set(signals.get("watching") or [])

        pool = sorted(
            (s for s in catalogue.values()
             if s.id not in seen and s.poster_path and (include_adult or not s.adult)
             and not EXCLUDED_GENRES & set(s.genres)),
            key=lambda s: s.popularity, reverse=True)
        used: Set[int] = set()
        themes: List[HomeTheme] = []

        def add(kind: str, title: str, subtitle: Optional[str], series: Iterable[TvItem]) -> bool:
            picked = [s for s in series if s.id not in used][:limit]
            if len(picked) < MIN_SERIES:
                return False
            used.update(s.id for s in picked)
            themes.append(HomeTheme(kind=kind, title=title, subtitle=subtitle, movies=[
                HomeThemeMovie(id=s.id, title=s.name, poster_path=s.poster_path) for s in picked]))
            return True

        liked = [(catalogue[i], w) for i, w in prefs.items() if w > 0 and i in catalogue]
        genres = _favorite_genres(liked)

        min_year = self.today().year - NEW_RELEASE_YEARS
        top_genres = set(genres[:3])
        recent = sorted((s for s in pool if s.first_air_year and s.first_air_year >= min_year),
                        key=lambda s: (bool(top_genres & set(s.genres)), s.popularity), reverse=True)
        add("new", "Les nouvelles séries",
            "Lancées récemment, dans vos genres préférés" if top_genres else "Lancées récemment", recent)

        actors = _favorite_actors(liked)
        if actors:
            names = self.taste_repository.get_person_names([a for a, _ in actors[:ACTORS_TRIED]])
            for actor_id, count in actors[:ACTORS_TRIED]:
                if actor_id in names and add("actor", f"Avec {names[actor_id]}", _liked(count),
                                              (s for s in pool if actor_id in s.actor_ids)):
                    break

        genre_ids = genres[:FAVORITE_GENRES_SHOWN] if genres else COLD_START_GENRES
        for genre_id in genre_ids:
            label = GENRE_TITLES[genre_id]
            add("genre", f"{label} à découvrir" if genres else f"{label} populaires",
                "Un de vos genres préférés" if genres else "Les plus populaires du moment",
                (s for s in pool if genre_id in s.genres))

        return themes


def combine_tv_signals(signals: Dict[str, object]) -> Dict[int, float]:
    """Une préférence par série : note (sur 10) ramenée entre -1 et 1, puis historique, visionnage, favoris."""
    prefs: Dict[int, float] = {}
    for tv_id, rating in (signals.get("ratings") or {}).items():
        prefs[tv_id] = (rating - 5) / 5
    for tv_id in signals.get("history") or []:
        prefs.setdefault(tv_id, HISTORY_WEIGHT)
    for tv_id in signals.get("watching") or []:
        prefs.setdefault(tv_id, WATCHING_WEIGHT)
    for tv_id in signals.get("favorites") or []:
        prefs[tv_id] = prefs.get(tv_id, 0.0) + FAVORITE_BONUS
    return {tv_id: max(-1.0, min(1.5, w)) for tv_id, w in prefs.items() if w != 0}


def _favorite_genres(liked: List[tuple]) -> List[int]:
    weights: Dict[int, float] = defaultdict(float)
    for series, weight in liked:
        for genre_id in series.genres:
            weights[genre_id] += weight
    return [g for g, _ in sorted(weights.items(), key=lambda x: x[1], reverse=True) if g in GENRE_TITLES]


def _favorite_actors(liked: List[tuple]) -> List[tuple]:
    """(acteur, nombre de séries aimées où il joue), le plus présent et le plus aimé d'abord."""
    weights: Dict[int, float] = defaultdict(float)
    counts: Dict[int, int] = defaultdict(int)
    for series, weight in liked:
        for actor_id in series.actor_ids:
            weights[actor_id] += weight
            counts[actor_id] += 1
    ranked = sorted(weights, key=lambda a: (counts[a], weights[a]), reverse=True)
    return [(a, counts[a]) for a in ranked]


def _liked(count: int) -> Optional[str]:
    return f"Vous avez aimé {count} de ses séries" if count > 1 else "Vous avez aimé une de ses séries"
