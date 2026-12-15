from typing import Optional

from sqlalchemy import delete, func, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert

from database.db import SessionLocal
from database.models import Playlist as DBPlaylist
from database.models import PlaylistMedia as DBPlaylistMedia
from database.models import t_user_watched_episode as t_watched
from repository.tv_cache import ensure_tv_in_db
from domain.interfaces.repositories.i_tv_watched_repository import ITvWatchedRepository


class TvWatchedRepository(ITvWatchedRepository):
    def find_watched(self, user_id: str, tv_id: int) -> list[dict]:
        with SessionLocal() as session:
            rows = session.execute(
                select(t_watched.c.season_number, t_watched.c.episode_number)
                .where(t_watched.c.user_id == user_id, t_watched.c.tv_id == tv_id)
                .order_by(t_watched.c.season_number, t_watched.c.episode_number)
            ).all()
        return [{"season_number": row.season_number, "episode_number": row.episode_number} for row in rows]

    def add_watched(self, user_id: str, tv_id: int, episodes: list[tuple[int, int, Optional[int]]]) -> None:
        """
        :param episodes: (season_number, episode_number, runtime in minutes or None)
        """
        if not episodes:
            return
        statement = pg_insert(t_watched).values([
            {"user_id": user_id, "tv_id": tv_id, "season_number": season, "episode_number": episode, "runtime": runtime}
            for season, episode, runtime in episodes
        ])
        # An episode already watched keeps its original date; only a missing runtime is filled in
        with SessionLocal() as session, session.begin():
            session.execute(
                statement.on_conflict_do_update(
                    constraint="user_watched_episode_pkey",
                    set_={"runtime": func.coalesce(t_watched.c.runtime, statement.excluded.runtime)},
                )
            )

    def remove_episode(self, user_id: str, tv_id: int, season_number: int, episode_number: int) -> None:
        with SessionLocal() as session, session.begin():
            session.execute(
                delete(t_watched).where(
                    t_watched.c.user_id == user_id,
                    t_watched.c.tv_id == tv_id,
                    t_watched.c.season_number == season_number,
                    t_watched.c.episode_number == episode_number,
                )
            )

    def remove_season(self, user_id: str, tv_id: int, season_number: int) -> None:
        with SessionLocal() as session, session.begin():
            session.execute(
                delete(t_watched).where(
                    t_watched.c.user_id == user_id,
                    t_watched.c.tv_id == tv_id,
                    t_watched.c.season_number == season_number,
                )
            )

    # Like movies: a series with at least one watched episode is in the user's "Historique" playlist

    def add_to_history(self, user_id: str, tv_id: int) -> None:
        with SessionLocal() as session, session.begin():
            history_id = self._history_id(session, user_id)
            if history_id is None:
                return

            # playlist_media.tv_id references tv.id: the series must be in the database first
            if not ensure_tv_in_db(session, tv_id):
                return

            # Already in the history: move it back to the top, like a movie reviewed again
            session.execute(
                pg_insert(DBPlaylistMedia)
                .values(playlist_id=history_id, tv_id=tv_id, add_date=func.now())
                .on_conflict_do_update(
                    index_elements=["playlist_id", "tv_id"],
                    index_where=text("tv_id IS NOT NULL"),
                    set_={"add_date": func.now()},
                )
            )

    def remove_from_history(self, user_id: str, tv_id: int) -> None:
        with SessionLocal() as session, session.begin():
            history_id = self._history_id(session, user_id)
            if history_id is None:
                return
            session.execute(
                delete(DBPlaylistMedia).where(
                    DBPlaylistMedia.playlist_id == history_id,
                    DBPlaylistMedia.tv_id == tv_id,
                )
            )

    @staticmethod
    def _history_id(session, user_id: str) -> Optional[str]:
        return session.scalar(
            select(DBPlaylist.id).where(DBPlaylist.user_id == user_id, DBPlaylist.title == "Historique")
        )
