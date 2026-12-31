"""Catalogue des séries en mémoire (genres, acteurs) et signaux de l'utilisateur sur les séries.

Même principe que le catalogue des films (RecommendationRepository) : chargé une fois, gardé
10 minutes, puis rechargé en arrière-plan pendant que l'ancien reste servi.
"""
import logging
import threading
import time
from collections import defaultdict
from typing import Dict, List, Optional

from sqlalchemy import Integer, cast, distinct, extract, func, select

from database.db import SessionLocal
from database.models import (
    Credit as DBCredit,
    Keyword as DBKeyword,
    MediaKeyword as DBMediaKeyword,
    Playlist as DBPlaylist,
    PlaylistMedia as DBPlaylistMedia,
    Review as DBReview,
    Tv as DBTv,
    t_tv_created_by,
    t_tv_tv_genre,
    t_user_watched_episode,
)
from domain.models.tv_item import TvItem

logger = logging.getLogger(__name__)

CATALOGUE_TTL_SECONDS = 600
ACTOR_CREDIT_TYPE = 1
TOP_BILLED_ORDER = 10
ROMANCE_KEYWORDS = ["romance", "love", "romantic comedy", "love triangle", "first love", "forbidden love",
                    "lovers", "falling in love", "romantic drama"]


class _TvCache:
    def __init__(self):
        self.lock = threading.Lock()
        self.loaded_at = 0.0
        self.items: Optional[Dict[int, TvItem]] = None
        self.refreshing = False


_cache = _TvCache()


class TvCatalogueRepository:
    def get_catalogue(self) -> Dict[int, TvItem]:
        if _cache.items is not None:
            if time.monotonic() - _cache.loaded_at >= CATALOGUE_TTL_SECONDS:
                self._refresh_in_background()
            return _cache.items
        with _cache.lock:
            if _cache.items is None:
                self._reload()
        return _cache.items

    def get_user_tv_signals(self, user_id: str) -> Dict[str, object]:
        """Séries notées (note moyenne de la série elle-même), favorites, dans l'historique, en cours."""
        with SessionLocal() as session:
            ratings = dict(session.execute(
                select(DBReview.tv_id, func.avg(DBReview.rating))
                .where(DBReview.user_id == user_id, DBReview.tv_id.is_not(None), DBReview.rating.is_not(None),
                       DBReview.season_number.is_(None), DBReview.episode_number.is_(None))
                .group_by(DBReview.tv_id)
            ).all())
            playlists: Dict[str, List[int]] = defaultdict(list)
            for title, tv_id in session.execute(
                select(DBPlaylist.title, DBPlaylistMedia.tv_id)
                .join(DBPlaylistMedia, DBPlaylistMedia.playlist_id == DBPlaylist.id)
                .where(DBPlaylist.user_id == user_id, DBPlaylist.title.in_(["Favoris", "Historique"]),
                       DBPlaylistMedia.tv_id.is_not(None))
            ).all():
                playlists[title].append(tv_id)
            watching = list(session.scalars(
                select(distinct(t_user_watched_episode.c.tv_id)).where(t_user_watched_episode.c.user_id == user_id)
            ))
        return {
            "ratings": {tv_id: float(avg) for tv_id, avg in ratings.items()},
            "favorites": playlists["Favoris"],
            "history": playlists["Historique"],
            "watching": watching,
        }

    # ------------------------------------------------------------ cache
    def _refresh_in_background(self) -> None:
        with _cache.lock:
            if _cache.refreshing:
                return
            _cache.refreshing = True

        def run():
            try:
                self._reload()
            except Exception:
                logger.exception("Rechargement du catalogue des séries échoué, l'ancien est conservé")
            finally:
                _cache.refreshing = False

        threading.Thread(target=run, daemon=True).start()

    def _reload(self) -> None:
        started = time.monotonic()
        items = self._load()
        _cache.items, _cache.loaded_at = items, time.monotonic()
        logger.warning("Catalogue des séries chargé : %d séries en %.1f s", len(items), time.monotonic() - started)

    def _load(self) -> Dict[int, TvItem]:
        with SessionLocal() as session:
            genres = dict(session.execute(
                select(t_tv_tv_genre.c.tv_id, func.array_agg(distinct(t_tv_tv_genre.c.genre_id)))
                .group_by(t_tv_tv_genre.c.tv_id)
            ).all())
            actors = dict(session.execute(
                select(DBCredit.tv_id, func.array_agg(distinct(DBCredit.person_id)))
                .where(DBCredit.tv_id.is_not(None), DBCredit.tv_season_id.is_(None),
                       DBCredit.tv_episode_id.is_(None), DBCredit.type == ACTOR_CREDIT_TYPE,
                       DBCredit.order < TOP_BILLED_ORDER)
                .group_by(DBCredit.tv_id)
            ).all())
            romance = set(session.scalars(
                select(distinct(DBMediaKeyword.tv_id))
                .join(DBKeyword, DBKeyword.id == DBMediaKeyword.keyword_id)
                .where(DBMediaKeyword.tv_id.is_not(None), func.lower(DBKeyword.name).in_(ROMANCE_KEYWORDS))
            ))
            keywords = dict(session.execute(
                select(DBMediaKeyword.tv_id, func.array_agg(distinct(DBMediaKeyword.keyword_id)))
                .where(DBMediaKeyword.tv_id.is_not(None)).group_by(DBMediaKeyword.tv_id)
            ).all())
            creators = dict(session.execute(
                select(t_tv_created_by.c.tv_id, func.array_agg(distinct(t_tv_created_by.c.person_id)))
                .group_by(t_tv_created_by.c.tv_id)
            ).all())
            rows = session.execute(
                select(DBTv.id, DBTv.name, DBTv.poster_path, DBTv.popularity,
                       cast(extract("year", DBTv.first_air_date), Integer), DBTv.adult,
                       DBTv.vote_count, DBTv.original_language, DBTv.number_of_seasons)
            ).all()
        return {
            tv_id: TvItem(id=tv_id, name=name, poster_path=poster_path, popularity=popularity or 0.0,
                          first_air_year=year, genres=list(genres[tv_id]),
                          actor_ids=list(actors.get(tv_id) or []), adult=bool(adult), vote_count=vote_count or 0,
                          romance=tv_id in romance, keyword_ids=list(keywords.get(tv_id) or []),
                          creator_ids=list(creators.get(tv_id) or []), original_language=language,
                          number_of_seasons=seasons)
            for tv_id, name, poster_path, popularity, year, adult, vote_count, language, seasons in rows
            if tv_id in genres
        }
