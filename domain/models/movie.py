from datetime import date
from dataclasses import dataclass
from typing import Optional

from domain.models.genre import Genre


@dataclass(frozen=True)
class MovieDetail:
    id: int
    adult: bool
    backdrop_path: str
    budget: int
    genres: list[Genre]
    original_language: str
    original_title: str
    overview: str
    poster_path: str
    release_date: date
    revenue: int
    runtime: int
    status: str
    title: str
    video: Optional[bool]
    infos_complete: bool
    age_restriction: Optional[str] = None
    casting: Optional[list] = None
    director: Optional[dict] = None
    composer: Optional[dict] = None
    video_key: Optional[str] = None
    providers: Optional[list] = None
    providers_link: Optional[str] = None

@dataclass(frozen=True)
class Movie:
    id: int
    adult: bool
    backdrop_path: str
    budget: int
    original_language: str
    original_title: str
    overview: str
    poster_path: str
    release_date: date
    revenue: int
    runtime: int
    status: str
    title: str
    video: Optional[bool]
    infos_complete: bool

class PopularMovieListItem:
    id: int
    adult: bool
    backdrop_path: str
    title: str
    origin_language: str
    original_title: str
    overview: str
    poster_path: str
    media_type: str
    genre_ids: list[int]
    popularity: int
    release_date: str
    video: bool
    vote_average: int
    vote_count: int

@dataclass(frozen=True)
class PopularMovieList:
    page: int
    results: list[PopularMovieListItem]
    total_pages: int
    total_results: int

@dataclass
class MediaItem:
    id: int
    image: str
    title: Optional[str] = None
    release_date: Optional[date] = None
    # "movie" or "tv": tells the app which detail page to open
    media_type: str = "movie"