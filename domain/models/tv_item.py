from dataclasses import dataclass, field
from typing import List, Optional


@dataclass
class TvItem:
    """Une série du catalogue, avec ce qu'il faut pour les carrousels de l'accueil."""
    id: int
    name: Optional[str]
    poster_path: Optional[str]
    popularity: float
    first_air_year: Optional[int] = None
    genres: List[int] = field(default_factory=list)
    actor_ids: List[int] = field(default_factory=list)
    adult: bool = False
    vote_count: int = 0
    keyword_ids: List[int] = field(default_factory=list)
    creator_ids: List[int] = field(default_factory=list)
    original_language: Optional[str] = None
    number_of_seasons: Optional[int] = None
    romance: bool = False      # mot-clé romance / amour (TMDB n'a pas de genre Romance pour les séries)
