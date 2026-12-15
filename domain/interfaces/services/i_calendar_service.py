from typing import Protocol, List
from datetime import date
from domain.models.event import Event, EventCreate
from domain.models.film_festivals import FilmFestival

class ICalendarService(Protocol):
    async def get_events_for_date(self, date: date) -> List[Event]:
        """Récupère les événements pour une date donnée"""
        ...

    async def get_festivals_for_date(self, date: date) -> List[FilmFestival]:
        """Récupère les festivals pour une date donnée"""
        ...

    async def has_events_on_date(self, date: date) -> bool:
        """Vérifie si une date a des événements"""
        ...

    async def create_event(self, event_data: EventCreate) -> Event:
        """Crée un nouvel événement"""
        ...

    async def delete_event(self, event_id: str) -> bool:
        """Supprime un événement"""
        ...
