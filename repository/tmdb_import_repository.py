"""Écriture en base de l'import TMDB (voir service/tmdb_import.py).

Chaque titre est écrit dans une seule transaction, en « upsert » : relancer l'import met à jour
sans dupliquer. Pour un titre déjà complet (crédits et mots-clés venus du remplissage initial),
on peut ne mettre à jour que la fiche et les plateformes (keep_people=True).
"""
from typing import Dict, Optional, Set

from sqlalchemy import and_, delete, func, select
from sqlalchemy.dialects.postgresql import insert

from database.db import SessionLocal
from database.models import (
    Credit, Department, Job, Keyword, MediaKeyword, MediaMediaProvider, MediaProvider,
    Movie, MovieGenre, Person, Tv, TvGenre, t_movie_movie_genre, t_tv_created_by, t_tv_tv_genre,
)
from service.tmdb_import import COUNTRY, MediaRows

PERSON_UPDATED = ("name", "profile_path", "known_for_department")


class TmdbImportRepository:
    def __init__(self):
        self._jobs: Dict[str, int] = {}
        self._departments: Dict[str, int] = {}

    # ------------------------------------------------------------ lecture
    def complete_ids(self, kind: str) -> Set[int]:
        model = Movie if kind == "movie" else Tv
        with SessionLocal() as session:
            return set(session.scalars(select(model.id).where(model.infos_complete.is_(True))))

    def ids_with_credits(self, kind: str) -> Set[int]:
        column = Credit.movie_id if kind == "movie" else Credit.tv_id
        with SessionLocal() as session:
            return set(session.scalars(select(column).where(column.is_not(None)).distinct()))

    # ------------------------------------------------------------ écriture
    def save(self, rows: MediaRows, keep_people: bool = False) -> None:
        is_movie = rows.kind == "movie"
        media_model, genre_model = (Movie, MovieGenre) if is_movie else (Tv, TvGenre)
        genre_link, link_column = (t_movie_movie_genre, "movie_id") if is_movie else (t_tv_tv_genre, "tv_id")
        media_filter = {link_column: rows.id}

        with SessionLocal() as session, session.begin():
            session.execute(
                insert(media_model).values(**rows.media).on_conflict_do_update(
                    index_elements=["id"], set_={k: v for k, v in rows.media.items() if k != "id"})
            )
            # Genres
            if rows.genres:
                session.execute(insert(genre_model).values(rows.genres).on_conflict_do_nothing())
            session.execute(delete(genre_link).where(getattr(genre_link.c, link_column) == rows.id))
            if rows.genres:
                session.execute(insert(genre_link).values(
                    [{**media_filter, "genre_id": g["id"]} for g in rows.genres]))

            # Plateformes en France (toujours rafraîchies)
            if rows.providers:
                session.execute(insert(MediaProvider).values(rows.providers).on_conflict_do_nothing())
            session.execute(delete(MediaMediaProvider).where(
                getattr(MediaMediaProvider, link_column) == rows.id, MediaMediaProvider.country == COUNTRY))
            if rows.providers:
                session.execute(insert(MediaMediaProvider).values(
                    [{**media_filter, "media_provider_id": p["id"], "country": COUNTRY} for p in rows.providers]))

            if keep_people:
                return

            # Mots-clés
            if rows.keywords:
                session.execute(insert(Keyword).values(rows.keywords).on_conflict_do_nothing())
            session.execute(delete(MediaKeyword).where(getattr(MediaKeyword, link_column) == rows.id))
            if rows.keywords:
                session.execute(insert(MediaKeyword).values(
                    [{**media_filter, "keyword_id": k["id"]} for k in rows.keywords]))

            # Personnes et crédits
            if rows.people:
                stmt = insert(Person).values(list(rows.people.values()))
                session.execute(stmt.on_conflict_do_update(
                    index_elements=["id"], set_={k: getattr(stmt.excluded, k) for k in PERSON_UPDATED}))
            credit_filter = getattr(Credit, link_column) == rows.id
            if not is_movie:   # crédits de la série seulement, pas ceux des saisons / épisodes
                credit_filter = and_(credit_filter, Credit.tv_season_id.is_(None), Credit.tv_episode_id.is_(None))
            session.execute(delete(Credit).where(credit_filter))
            if rows.credits:
                session.execute(insert(Credit).values([
                    {**media_filter, "person_id": c["person_id"], "type": c["type"],
                     "job_id": self._job_id(session, c["job"], c.get("department")),
                     "character": c["character"], "order": c["order"]}
                    for c in rows.credits
                ]))
            if not is_movie:
                session.execute(delete(t_tv_created_by).where(t_tv_created_by.c.tv_id == rows.id))
                if rows.creators:
                    session.execute(insert(t_tv_created_by).values(
                        [{"tv_id": rows.id, "person_id": p} for p in dict.fromkeys(rows.creators)]))

    def forget_cache(self) -> None:
        """Après une transaction annulée, des métiers créés pendant celle-ci n'existent plus."""
        self._jobs.clear()
        self._departments.clear()

    # ------------------------------------------------------------ référentiels
    def _job_id(self, session, name: str, department: Optional[str]) -> int:
        """Id du métier (« Director »…), créé s'il n'existe pas encore."""
        if name not in self._jobs:
            existing = session.scalar(select(func.min(Job.id)).where(Job.name == name))
            if existing is None:
                existing = session.scalar(insert(Job).values(
                    name=name, department_id=self._department_id(session, department)).returning(Job.id))
            self._jobs[name] = existing
        return self._jobs[name]

    def _department_id(self, session, name: Optional[str]) -> Optional[int]:
        if not name:
            return None
        if name not in self._departments:
            existing = session.scalar(select(Department.id).where(Department.name == name))
            if existing is None:
                existing = session.scalar(insert(Department).values(name=name).returning(Department.id))
            self._departments[name] = existing
        return self._departments[name]
