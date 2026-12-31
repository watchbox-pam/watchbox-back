"""Carrousels thématiques de l'accueil, construits à partir des goûts de l'utilisateur.

- « Avec {acteur} » et « Réalisé par {réalisateur} » : les personnes du profil de goûts
  (pondérées par la rareté, pour éviter les têtes d'affiche présentes partout) ;
- « {Genre} à découvrir » : le genre qui revient le plus dans ce qu'il aime ;
- « Les nouveautés » : sorties récentes populaires, ses genres préférés d'abord.

Les films déjà vus, notés, swipés ou passés sont écartés, et aucun film n'apparaît dans deux
carrousels. Tout vient du catalogue en mémoire (RecommendationRepository) : pas de requête lourde.
"""
from collections import defaultdict
from datetime import date
from typing import Callable, Dict, Iterable, List, Optional, Set

from domain.interfaces.repositories.i_recommendation_repository import IRecommendationRepository
from domain.interfaces.repositories.i_taste_profile_repository import ITasteProfileRepository
from domain.interfaces.services.i_taste_profile_service import ITasteProfileService
from domain.models.home_theme import HomeTheme, HomeThemeMovie
from domain.models.movie_recommendation import MovieRecommendation
from service.taste_profile_service import ACTOR_JOB_ID, DIRECTOR_JOB_ID, combine_signals

MIN_MOVIES = 5            # en dessous, le carrousel n'est pas affiché
PEOPLE_TRIED = 3          # si le 1er acteur n'a pas assez de films inédits, on essaie le suivant
NEW_RELEASE_YEARS = 1     # « nouveautés » : sortis cette année ou l'an dernier
COLD_START_GENRES = [35, 28]   # nouvel utilisateur : comédies et action

# Libellés au pluriel des genres TMDB, pour les titres de carrousel
GENRE_TITLES = {
    28: "Films d'action", 12: "Films d'aventure", 16: "Films d'animation", 35: "Comédies",
    80: "Polars", 99: "Documentaires", 18: "Drames", 10751: "Films familiaux", 14: "Films fantastiques",
    36: "Films historiques", 27: "Films d'horreur", 10402: "Films musicaux", 9648: "Films à suspense",
    10749: "Romances", 878: "Films de science-fiction", 53: "Thrillers", 10752: "Films de guerre",
    37: "Westerns",
}


class HomeThemesService:
    def __init__(self, taste_service: ITasteProfileService, taste_repository: ITasteProfileRepository,
                 recommendation_repository: IRecommendationRepository, today: Callable[[], date] = date.today):
        self.taste_service = taste_service
        self.taste_repository = taste_repository
        self.recommendation_repository = recommendation_repository
        self.today = today

    def get_themes(self, user_id: str, limit: int = 15, include_adult: bool = False) -> List[HomeTheme]:
        signals = self.taste_repository.get_user_signals(user_id)
        prefs = combine_signals(signals)
        seen = self._seen_ids(user_id, signals)

        catalogue = self.recommendation_repository.find_candidates(
            list(self.recommendation_repository.get_movie_genres()), include_adult)
        by_id = {m.id: m for m in catalogue}
        # Candidats : inédits, avec affiche, du plus populaire au moins populaire
        pool = sorted((m for m in catalogue if m.id not in seen and m.poster_path),
                      key=lambda m: m.popularity or 0, reverse=True)
        used: Set[int] = set()
        themes: List[HomeTheme] = []

        def add(kind: str, title: str, subtitle: Optional[str], movies: Iterable[MovieRecommendation]) -> bool:
            picked = [m for m in movies if m.id not in used][:limit]
            if len(picked) < MIN_MOVIES:
                return False
            used.update(m.id for m in picked)
            themes.append(HomeTheme(kind=kind, title=title, subtitle=subtitle, movies=[
                HomeThemeMovie(id=m.id, title=m.title, poster_path=m.poster_path) for m in picked]))
            return True

        genres = self._favorite_genres(prefs, by_id)
        # Nouveautés en premier (sinon un carrousel de genre les prendrait) : sorties récentes, les genres préférés d'abord
        min_year = self.today().year - NEW_RELEASE_YEARS
        recent = [m for m in pool if m.release_year and m.release_year >= min_year]
        top_genres = set(genres[:3])
        recent.sort(key=lambda m: (bool(top_genres & set(m.genres or [])), m.popularity or 0), reverse=True)
        add("new", "Les nouveautés",
            "Sorties récentes dans vos genres préférés" if top_genres else "Sorties récentes", recent)

        if prefs:
            profile = self.taste_service.build_profile(user_id)
            for person in profile.actors[:PEOPLE_TRIED]:
                if add("actor", f"Avec {person.name}", _liked(person.count),
                       (m for m in pool if _has_person(m, person.id, ACTOR_JOB_ID))):
                    break
            for person in profile.directors[:PEOPLE_TRIED]:
                if add("director", f"Réalisé par {person.name}", _liked(person.count),
                       (m for m in pool if _has_person(m, person.id, DIRECTOR_JOB_ID))):
                    break

        # Genres : le préféré (ou deux genres populaires pour un nouvel utilisateur)
        genre_ids = genres[:1] if genres else COLD_START_GENRES
        subtitle = "Votre genre préféré" if genres else "Les plus populaires du moment"
        for genre_id in genre_ids:
            label = GENRE_TITLES.get(genre_id)
            if label:
                add("genre", f"{label} à découvrir" if genres else f"{label} populaires", subtitle,
                    (m for m in pool if genre_id in (m.genres or [])))

        return themes

    # ------------------------------------------------------------ données
    def _seen_ids(self, user_id: str, signals: Dict[str, object]) -> Set[int]:
        seen = set(signals.get("ratings") or {})
        for key in ("favorites", "history", "likes", "dislikes"):
            seen.update(signals.get(key) or [])
        seen.update(self.recommendation_repository.get_skip_movie_ids(user_id))
        return seen

    @staticmethod
    def _favorite_genres(prefs: Dict[int, float], by_id: Dict[int, MovieRecommendation]) -> List[int]:
        weights: Dict[int, float] = defaultdict(float)
        for movie_id, weight in prefs.items():
            movie = by_id.get(movie_id)
            if movie and weight > 0:
                for genre_id in movie.genres or []:
                    weights[genre_id] += weight
        return [g for g, _ in sorted(weights.items(), key=lambda x: x[1], reverse=True) if g in GENRE_TITLES]


def _has_person(movie: MovieRecommendation, person_id: int, job_id: int) -> bool:
    return any(c.get("person_id") == person_id and c.get("job_id") == job_id for c in movie.credits or [])


def _liked(count: int) -> Optional[str]:
    if count <= 0:
        return None
    return f"Vous avez aimé {count} de ses films" if count > 1 else "Vous avez aimé un de ses films"
