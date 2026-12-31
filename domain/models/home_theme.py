from typing import List, Optional

from pydantic import BaseModel, Field


class HomeThemeMovie(BaseModel):
    id: int
    title: Optional[str] = None
    poster_path: Optional[str] = None


class HomeTheme(BaseModel):
    """Un carrousel thématique de l'accueil (« Avec … », « Réalisé par … », un genre, les nouveautés)."""
    kind: str                      # actor | director | genre | new
    title: str
    subtitle: Optional[str] = None
    movies: List[HomeThemeMovie] = Field(default_factory=list)
