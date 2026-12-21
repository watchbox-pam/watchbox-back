from typing import Dict, List, Set, Tuple

from sqlalchemy import func, or_, select

from database.db import SessionLocal
from database.models import (
    Credit as DBCredit,
    Keyword as DBKeyword,
    MediaMediaProvider as DBMediaMediaProvider,
    Movie as DBMovie,
    Person as DBPerson,
    UserMediaProvider as DBUserMediaProvider,
)
from domain.interfaces.repositories.i_chat_repository import IChatRepository

COUNTRY = "FR"   # même pays que l'onboarding


class ChatRepository(IChatRepository):
    def resolve_people(self, names: List[str]) -> Dict[str, Tuple[int, str]]:
        result: Dict[str, Tuple[int, str]] = {}
        if not names:
            return result
        with SessionLocal() as session:
            for name in names:
                credits = func.count(DBCredit.id)
                row = session.execute(
                    select(DBPerson.id, DBPerson.name)
                    .outerjoin(DBCredit, DBCredit.person_id == DBPerson.id)
                    .where(func.lower(DBPerson.name) == name.lower())
                    .group_by(DBPerson.id, DBPerson.name)
                    .order_by(credits.desc())
                    .limit(1)
                ).first()
                if row is None and len(name.split()) == 1:
                    # « Scorsese » seul : nom de famille, la personne la plus créditée
                    row = session.execute(
                        select(DBPerson.id, DBPerson.name)
                        .join(DBCredit, DBCredit.person_id == DBPerson.id)
                        .where(DBPerson.name.ilike(f"% {name}"))
                        .group_by(DBPerson.id, DBPerson.name)
                        .order_by(credits.desc())
                        .limit(1)
                    ).first()
                if row is not None:
                    result[name] = (row[0], row[1])
        return result

    def resolve_titles(self, titles: List[str]) -> Dict[str, Tuple[int, str]]:
        result: Dict[str, Tuple[int, str]] = {}
        if not titles:
            return result
        with SessionLocal() as session:
            for title in titles:
                row = session.execute(
                    select(DBMovie.id, DBMovie.title)
                    .where(or_(func.lower(DBMovie.title) == title.lower(),
                               func.lower(DBMovie.original_title) == title.lower()))
                    .order_by(DBMovie.popularity.desc().nulls_last())
                    .limit(1)
                ).first()
                if row is not None:
                    result[title] = (row[0], row[1])
        return result

    def resolve_keywords(self, names: List[str]) -> Dict[str, int]:
        if not names:
            return {}
        with SessionLocal() as session:
            rows = session.execute(
                select(func.lower(DBKeyword.name), DBKeyword.id)
                .where(func.lower(DBKeyword.name).in_([n.lower() for n in names]))
            ).all()
        return {name: keyword_id for name, keyword_id in rows}

    def get_runtimes(self, movie_ids: List[int]) -> Dict[int, int]:
        if not movie_ids:
            return {}
        with SessionLocal() as session:
            return dict(session.execute(
                select(DBMovie.id, DBMovie.runtime)
                .where(DBMovie.id.in_(movie_ids), DBMovie.runtime.is_not(None), DBMovie.runtime > 0)
            ).all())

    def get_available_movie_ids(self, user_id: str) -> Tuple[bool, Set[int]]:
        with SessionLocal() as session:
            provider_ids = list(session.execute(
                select(DBUserMediaProvider.media_provider_id).where(DBUserMediaProvider.user_id == user_id)
            ).scalars())
            if not provider_ids:
                return False, set()
            movie_ids = session.execute(
                select(DBMediaMediaProvider.movie_id).distinct()
                .where(
                    DBMediaMediaProvider.media_provider_id.in_(provider_ids),
                    DBMediaMediaProvider.country == COUNTRY,
                    DBMediaMediaProvider.movie_id.is_not(None),
                )
            ).scalars()
            return True, set(movie_ids)
