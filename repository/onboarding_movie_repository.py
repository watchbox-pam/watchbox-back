from typing import Any, Dict, List

from sqlalchemy import exists, false, func, select

from database.db import SessionLocal
from database.models import Movie as DBMovie
from database.models import Playlist as DBPlaylist
from database.models import MediaMediaProvider as DBMediaMediaProvider
from database.models import PlaylistMedia as DBPlaylistMedia
from database.models import Review as DBReview
from database.models import Swipe as DBSwipe
from database.models import t_movie_movie_genre
from domain.interfaces.repositories.i_onboarding_movie_repository import IOnboardingMovieRepository


class OnboardingMovieRepository(IOnboardingMovieRepository):
    COUNTRY = "FR"

    def get_candidates(self, user_id: str, include_adult: bool, provider_ids: List[int], pool_size: int) -> List[Dict[str, Any]]:
        genre_ids = (
            select(func.array_agg(t_movie_movie_genre.c.genre_id))
            .where(t_movie_movie_genre.c.movie_id == DBMovie.id)
            .correlate(DBMovie)
            .scalar_subquery()
        )

        if provider_ids:
            available = exists().where(
                DBMediaMediaProvider.movie_id == DBMovie.id,
                DBMediaMediaProvider.country == self.COUNTRY,
                DBMediaMediaProvider.media_provider_id.in_(provider_ids),
            )
        else:
            available = false()

        # Sans plateforme, `available` vaut la constante false : PostgreSQL refuse un ORDER BY sur une
        # constante ("non-integer constant in ORDER BY"), on ne trie alors que sur la popularité.
        order_by = [DBMovie.popularity.desc().nulls_last()]
        if provider_ids:
            order_by.insert(0, available.desc())

        query = (
            select(
                DBMovie.id,
                DBMovie.title,
                DBMovie.poster_path,
                DBMovie.popularity,
                genre_ids.label("genre_ids"),
                available.label("available"),
            )
            .where(
                DBMovie.poster_path.is_not(None),
                DBMovie.title.is_not(None),
                # Mêmes exclusions que /movies/random : déjà swipé, noté ou en playlist
                ~exists().where(DBSwipe.user_id == user_id, DBSwipe.movie_id == DBMovie.id),
                # Seules les lignes avec note comptent : un simple commentaire n'exclut pas le film
                ~exists().where(DBReview.user_id == user_id, DBReview.movie_id == DBMovie.id,
                                DBReview.rating != None),  # noqa: E711
                ~exists().where(
                    DBPlaylistMedia.playlist_id == DBPlaylist.id,
                    DBPlaylist.user_id == user_id,
                    DBPlaylistMedia.movie_id == DBMovie.id,
                ),
            )
            .order_by(*order_by)
            .limit(pool_size)
        )
        if not include_adult:
            query = query.where((DBMovie.adult == False) | (DBMovie.adult == None))  # noqa: E711,E712

        with SessionLocal() as session:
            rows = session.execute(query).all()

        return [
            {
                "id": row.id,
                "title": row.title,
                "poster_path": row.poster_path,
                "popularity": row.popularity,
                "genre_ids": list(row.genre_ids or []),
                "available": bool(row.available),
            }
            for row in rows
        ]