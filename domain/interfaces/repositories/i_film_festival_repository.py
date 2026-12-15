from typing import Protocol, List, Optional
from domain.models.film_festivals import FilmFestival

class IFilmFestivalRepository(Protocol):
    async def get_all_festivals(self) -> List[FilmFestival]:
        """Récupère tous les festivals"""
        ...

    async def get_festivals_by_year(self, year: int) -> List[FilmFestival]:
        """Récupère les festivals pour une année donnée"""
        ...

    async def get_festival_by_id(self, festival_id: str) -> Optional[FilmFestival]:
        """Récupère un festival par son ID"""
        ...
