import datetime

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from database.models import Tv as DBTv
from utils.tmdb_service import call_tmdb_api


def ensure_tv_in_db(session, tv_id: int) -> bool:
    """
    Saves the series in the tv table if it is not there yet (from TMDB), like movies added to a playlist.
    playlist_media.tv_id references tv.id, so a series must be in the database before going into a playlist.
    :return: False if the series doesn't exist on TMDB
    """
    if session.scalar(select(DBTv.id).where(DBTv.id == tv_id)) is not None:
        return True

    tmdb = call_tmdb_api(f"/tv/{tv_id}?language=fr-FR")
    if not tmdb or "id" not in tmdb:
        return False

    first_air_date = tmdb.get("first_air_date")
    session.execute(
        pg_insert(DBTv).values(
            id=tmdb["id"],
            name=tmdb.get("name"),
            original_name=tmdb.get("original_name"),
            original_language=tmdb.get("original_language"),
            overview=tmdb.get("overview"),
            poster_path=tmdb.get("poster_path"),
            backdrop_path=tmdb.get("backdrop_path"),
            first_air_date=datetime.date.fromisoformat(first_air_date) if first_air_date else None,
            adult=tmdb.get("adult"),
            popularity=tmdb.get("popularity"),
            number_of_seasons=tmdb.get("number_of_seasons"),
            number_of_episodes=tmdb.get("number_of_episodes"),
            infos_complete=False,
        ).on_conflict_do_nothing(index_elements=["id"])
    )
    return True
