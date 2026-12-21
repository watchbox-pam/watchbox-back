from collections import defaultdict
from typing import Dict, List, Tuple

from sqlalchemy import and_, func, or_, select

from database.db import SessionLocal
from database.models import (
    Credit as DBCredit,
    Keyword as DBKeyword,
    MediaKeyword as DBMediaKeyword,
    Movie as DBMovie,
    Person as DBPerson,
    Playlist as DBPlaylist,
    PlaylistMedia as DBPlaylistMedia,
    Review as DBReview,
    Swipe as DBSwipe,
)
from domain.interfaces.repositories.i_taste_profile_repository import ITasteProfileRepository


class TasteProfileRepository(ITasteProfileRepository):
    def get_user_signals(self, user_id: str) -> Dict[str, object]:
        with SessionLocal() as session:
            ratings = dict(session.execute(
                select(DBReview.movie_id, func.avg(DBReview.rating))
                .where(
                    DBReview.user_id == user_id,
                    DBReview.movie_id.is_not(None),
                    DBReview.rating.is_not(None),
                )
                .group_by(DBReview.movie_id)
            ).all())

            playlists: Dict[str, List[int]] = defaultdict(list)
            for title, movie_id in session.execute(
                select(DBPlaylist.title, DBPlaylistMedia.movie_id)
                .join(DBPlaylistMedia, DBPlaylistMedia.playlist_id == DBPlaylist.id)
                .where(
                    DBPlaylist.user_id == user_id,
                    DBPlaylist.title.in_(["Favoris", "Historique"]),
                    DBPlaylistMedia.movie_id.is_not(None),
                )
            ).all():
                playlists[title].append(movie_id)

            swipes: Dict[str, List[int]] = defaultdict(list)
            for direction, movie_id in session.execute(
                select(DBSwipe.direction, DBSwipe.movie_id).where(
                    DBSwipe.user_id == user_id,
                    DBSwipe.direction.in_(["like", "dislike"]),
                    DBSwipe.movie_id.is_not(None),
                )
            ).all():
                swipes[direction].append(movie_id)

        return {
            "ratings": {movie_id: float(avg) for movie_id, avg in ratings.items()},
            "favorites": playlists["Favoris"],
            "history": playlists["Historique"],
            "likes": swipes["like"],
            "dislikes": swipes["dislike"],
        }

    def get_person_names(self, person_ids: List[int]) -> Dict[int, str]:
        if not person_ids:
            return {}
        with SessionLocal() as session:
            return dict(session.execute(
                select(DBPerson.id, DBPerson.name).where(DBPerson.id.in_(person_ids))
            ).all())

    def get_keyword_names(self, keyword_ids: List[int]) -> Dict[int, str]:
        if not keyword_ids:
            return {}
        with SessionLocal() as session:
            return dict(session.execute(
                select(DBKeyword.id, DBKeyword.name).where(DBKeyword.id.in_(keyword_ids))
            ).all())

    def get_document_frequencies(self, person_ids: List[int], keyword_ids: List[int]) -> Tuple[int, Dict[int, int], Dict[int, int]]:
        with SessionLocal() as session:
            total = session.execute(select(func.count()).select_from(DBMovie)).scalar_one()
            people: Dict[int, int] = {}
            if person_ids:
                # Mêmes crédits que le scoring : acteurs principaux (order < 10) et réalisateurs
                people = dict(session.execute(
                    select(DBCredit.person_id, func.count(func.distinct(DBCredit.movie_id)))
                    .where(
                        DBCredit.person_id.in_(person_ids),
                        DBCredit.movie_id.is_not(None),
                        or_(and_(DBCredit.type == 1, DBCredit.order < 10), DBCredit.job_id == 537),
                    )
                    .group_by(DBCredit.person_id)
                ).all())
            keywords: Dict[int, int] = {}
            if keyword_ids:
                keywords = dict(session.execute(
                    select(DBMediaKeyword.keyword_id, func.count(func.distinct(DBMediaKeyword.movie_id)))
                    .where(DBMediaKeyword.keyword_id.in_(keyword_ids), DBMediaKeyword.movie_id.is_not(None))
                    .group_by(DBMediaKeyword.keyword_id)
                ).all())
        return total, people, keywords
