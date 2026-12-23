from typing import Dict, List, Protocol, Set, Tuple


class IChatRepository(Protocol):
    def resolve_people(self, names: List[str]) -> Dict[str, Tuple[int, str]]:
        """Nom demandé -> (person_id, nom en base). La personne la plus créditée l'emporte en cas d'homonymie."""
        ...

    def resolve_titles(self, titles: List[str]) -> Dict[str, Tuple[int, str]]:
        """Titre demandé -> (movie_id, titre en base), le plus populaire en cas d'ambiguïté."""
        ...

    def resolve_keywords(self, names: List[str]) -> Dict[str, int]:
        """Mot-clé (anglais, TMDB) -> keyword_id, seulement ceux qui existent en base."""
        ...

    def get_runtimes(self, movie_ids: List[int]) -> Dict[int, int]:
        ...

    def get_original_languages(self) -> Dict[int, str]:
        """Langue originale de chaque film du catalogue (code ISO 639-1)."""
        ...

    def get_streamable_movie_ids(self) -> Set[int]:
        """Films disponibles sur au moins une plateforme de streaming en France."""
        ...

    def get_available_movie_ids(self, user_id: str) -> Tuple[bool, Set[int]]:
        """(l'utilisateur a choisi des plateformes ?, films disponibles sur ses plateformes)."""
        ...

    def get_overviews(self, movie_ids: List[int]) -> Dict[int, str]:
        """Résumés (fr) des films demandés ; les films sans résumé sont absents."""
        ...
