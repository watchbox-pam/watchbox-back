from typing import List, Protocol

from domain.models.movie_list_item import MovieListItem


class IOnboardingMovieService(Protocol):
    def get_onboarding_movies(self, user_id: str, count: int, include_adult: bool) -> List[MovieListItem]:
        """
        Films à swiper pendant l'onboarding : populaires, variés en genres,
        en priorité disponibles sur les plateformes de l'utilisateur.
        """
        ...
