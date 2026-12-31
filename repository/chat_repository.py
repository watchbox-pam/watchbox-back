from typing import Dict, List, Set, Tuple

from sqlalchemy import func, or_, select

from database.db import SessionLocal
from database.models import (
    Credit as DBCredit,
    Keyword as DBKeyword,
    MediaKeyword as DBMediaKeyword,
    MediaMediaProvider as DBMediaMediaProvider,
    Movie as DBMovie,
    Person as DBPerson,
    Tv as DBTv,
    UserMediaProvider as DBUserMediaProvider,
)
from domain.interfaces.repositories.i_chat_repository import IChatRepository

COUNTRY = "FR"   # même pays que l'onboarding
FUZZY_KEYWORDS = 3   # mots-clés approchés retenus par thème introuvable tel quel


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
        """Mots-clés exacts ; à défaut, ceux qui contiennent le terme (les plus fréquents d'abord)."""
        if not names:
            return {}
        result: Dict[str, int] = {}
        with SessionLocal() as session:
            exact = dict(session.execute(
                select(func.lower(DBKeyword.name), DBKeyword.id)
                .where(func.lower(DBKeyword.name).in_([n.lower() for n in names]))
            ).all())
            result.update(exact)
            for name in names:
                if name.lower() in exact or len(name) < 4:
                    continue
                usage = func.count(DBMediaKeyword.movie_id)
                rows = session.execute(
                    select(DBKeyword.name, DBKeyword.id)
                    .join(DBMediaKeyword, DBMediaKeyword.keyword_id == DBKeyword.id)
                    .where(DBKeyword.name.ilike(f"%{name}%"))
                    .group_by(DBKeyword.id, DBKeyword.name)
                    .order_by(usage.desc())
                    .limit(FUZZY_KEYWORDS)
                ).all()
                for keyword_name, keyword_id in rows:
                    result[keyword_name.lower()] = keyword_id
        return result

    def get_runtimes(self, movie_ids: List[int]) -> Dict[int, int]:
        if not movie_ids:
            return {}
        with SessionLocal() as session:
            return dict(session.execute(
                select(DBMovie.id, DBMovie.runtime)
                .where(DBMovie.id.in_(movie_ids), DBMovie.runtime.is_not(None), DBMovie.runtime > 0)
            ).all())

    def get_overviews(self, movie_ids: List[int]) -> Dict[int, str]:
        if not movie_ids:
            return {}
        with SessionLocal() as session:
            return dict(session.execute(
                select(DBMovie.id, DBMovie.overview)
                .where(DBMovie.id.in_(movie_ids), DBMovie.overview.is_not(None), DBMovie.overview != "")
            ).all())

    def get_original_languages(self) -> Dict[int, str]:
        with SessionLocal() as session:
            return dict(session.execute(
                select(DBMovie.id, DBMovie.original_language).where(DBMovie.original_language.is_not(None))
            ).all())

    def get_streamable_movie_ids(self) -> Set[int]:
        with SessionLocal() as session:
            return set(session.execute(
                select(DBMediaMediaProvider.movie_id).distinct()
                .where(DBMediaMediaProvider.country == COUNTRY, DBMediaMediaProvider.movie_id.is_not(None))
            ).scalars())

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

    # ------------------------------------------------------------ séries
    def resolve_tv_titles(self, titles: List[str]) -> Dict[str, Tuple[int, str]]:
        result: Dict[str, Tuple[int, str]] = {}
        if not titles:
            return result
        with SessionLocal() as session:
            for title in titles:
                row = session.execute(
                    select(DBTv.id, DBTv.name)
                    .where(or_(func.lower(DBTv.name) == title.lower(),
                               func.lower(DBTv.original_name) == title.lower()))
                    .order_by(DBTv.popularity.desc().nulls_last())
                    .limit(1)
                ).first()
                if row is not None:
                    result[title] = (row[0], row[1])
        return result

    def get_tv_overviews(self, tv_ids: List[int]) -> Dict[int, str]:
        if not tv_ids:
            return {}
        with SessionLocal() as session:
            return dict(session.execute(
                select(DBTv.id, DBTv.overview)
                .where(DBTv.id.in_(tv_ids), DBTv.overview.is_not(None), DBTv.overview != "")
            ).all())

    def get_streamable_tv_ids(self) -> Set[int]:
        with SessionLocal() as session:
            return set(session.execute(
                select(DBMediaMediaProvider.tv_id).distinct()
                .where(DBMediaMediaProvider.country == COUNTRY, DBMediaMediaProvider.tv_id.is_not(None))
            ).scalars())

    def get_available_tv_ids(self, user_id: str) -> Tuple[bool, Set[int]]:
        with SessionLocal() as session:
            provider_ids = list(session.execute(
                select(DBUserMediaProvider.media_provider_id).where(DBUserMediaProvider.user_id == user_id)
            ).scalars())
            if not provider_ids:
                return False, set()
            return True, set(session.execute(
                select(DBMediaMediaProvider.tv_id).distinct()
                .where(DBMediaMediaProvider.media_provider_id.in_(provider_ids),
                       DBMediaMediaProvider.country == COUNTRY, DBMediaMediaProvider.tv_id.is_not(None))
            ).scalars())
