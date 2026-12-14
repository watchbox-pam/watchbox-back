from datetime import datetime
from typing import List

from sqlalchemy import and_, delete, exists, func, insert, literal_column, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from domain.interfaces.repositories.i_review_repository import IReviewRepository
from domain.models.review import Review, UserInfo
from database.db import SessionLocal
from repository.tv_cache import ensure_tv_in_db
from database.models import (
    MlTrainingCounter as DBMlTrainingCounter,
    Review as DBReview,
    ReviewLike as DBReviewLike,
    ReviewReport as DBReviewReport,
    User as DBUser,
)

# Motifs de signalement acceptés (repris côté app)
REPORT_REASONS = ("spam", "harassment", "hate", "spoiler", "inappropriate", "other")


def _tv_filter(tv_id: int, season_number: int | None, episode_number: int | None) -> list:
    """Conditions SQL ciblant exactement une série, une saison ou un épisode."""
    def same(column, value):
        return column.is_(None) if value is None else column == value
    return [
        DBReview.tv_id == tv_id,
        same(DBReview.season_number, season_number),
        same(DBReview.episode_number, episode_number),
    ]


def _validate_target(review: Review) -> None:
    """Une review porte soit sur un film, soit sur une série / saison / épisode."""
    if (review.movieId is None) == (review.tvId is None):
        raise ValueError("Une review porte sur un film ou sur une série")
    if review.tvId is None and (review.seasonNumber is not None or review.episodeNumber is not None):
        raise ValueError("Saison ou épisode sans série")
    if review.episodeNumber is not None and review.seasonNumber is None:
        raise ValueError("Épisode sans saison")


class ReviewRepository(IReviewRepository):
    def create_review(self, review: Review) -> bool:
        """Enregistre la note et/ou le commentaire d'un utilisateur.

        - La note est unique par utilisateur et par film (ou série / saison / épisode) :
          une nouvelle note remplace l'ancienne.
        - Chaque commentaire est une nouvelle ligne sans note : ils s'accumulent.

        Renvoie True si c'est une nouvelle note (pour le compteur de réentraînement).
        """
        comment = review.comment.strip() if review.comment else None
        if review.rating is None and not comment:
            raise ValueError("Une note ou un commentaire est requis")
        _validate_target(review)

        now = datetime.now()
        is_new_rating = False
        with SessionLocal() as session:
            # review.tv_id référence tv.id : la série doit être en base
            if review.tvId is not None and not ensure_tv_in_db(session, review.tvId):
                raise ValueError("Série introuvable")

            if review.rating is not None:
                stmt = pg_insert(DBReview).values(
                    rating=review.rating,
                    comment=None,
                    has_spoiler_warning=False,
                    movie_id=review.movieId,
                    tv_id=review.tvId,
                    tv_episode_id=review.tvEpisodeId,
                    season_number=review.seasonNumber,
                    episode_number=review.episodeNumber,
                    user_id=review.userId,
                    created_at=now
                )
                conflict_set = {
                    "rating": stmt.excluded.rating,
                    "created_at": stmt.excluded.created_at,
                }
                if review.movieId is not None:
                    stmt = stmt.on_conflict_do_update(
                        index_elements=["user_id", "movie_id"],
                        index_where=and_(DBReview.movie_id.isnot(None), DBReview.rating.isnot(None)),
                        set_=conflict_set,
                    )
                else:
                    stmt = stmt.on_conflict_do_update(
                        index_elements=[
                            DBReview.user_id,
                            DBReview.tv_id,
                            func.coalesce(DBReview.season_number, -1),
                            func.coalesce(DBReview.episode_number, -1),
                        ],
                        index_where=and_(DBReview.tv_id.isnot(None), DBReview.rating.isnot(None)),
                        set_=conflict_set,
                    )
                is_new_rating = session.execute(stmt.returning(literal_column("xmax = 0"))).scalar_one()

            if comment:
                parent_id = self._resolve_parent_id(session, review)
                session.execute(insert(DBReview).values(
                    parent_id=parent_id,
                    rating=None,
                    comment=comment,
                    has_spoiler_warning=review.isSpoiler,
                    movie_id=review.movieId,
                    tv_id=review.tvId,
                    tv_episode_id=review.tvEpisodeId,
                    season_number=review.seasonNumber,
                    episode_number=review.episodeNumber,
                    user_id=review.userId,
                    created_at=now
                ))

            session.commit()
        return is_new_rating

    @staticmethod
    def _resolve_parent_id(session, review: Review) -> int | None:
        """Vérifie le commentaire parent (même film, ou même série / saison / épisode).
        Les réponses n'ont qu'un niveau (comme Instagram) : répondre à une réponse
        rattache au commentaire principal."""
        if review.parentId is None:
            return None
        parent = session.get(DBReview, review.parentId)
        same_target = parent is not None and (
            parent.movie_id, parent.tv_id, parent.season_number, parent.episode_number
        ) == (review.movieId, review.tvId, review.seasonNumber, review.episodeNumber)
        if not same_target or parent.comment is None:
            raise ValueError("Commentaire parent introuvable")
        return parent.parent_id or parent.id

    def get_reviews_by_media(self, media_id: int, current_user_id: str) -> List[Review]:
        """Commentaires d'un film."""
        return self._get_reviews([DBReview.movie_id == media_id], current_user_id)

    def get_reviews_by_tv(
        self, tv_id: int, season_number: int | None, episode_number: int | None, current_user_id: str
    ) -> List[Review]:
        """Commentaires d'une série, d'une saison ou d'un épisode."""
        return self._get_reviews(_tv_filter(tv_id, season_number, episode_number), current_user_id)

    def _get_reviews(self, target: list, current_user_id: str) -> List[Review]:
        """Commentaires de la cible (réponses incluses, avec parentId), du plus récent au plus ancien,
        avec leurs likes."""
        reviews = []
        try:
            with SessionLocal() as session:
                likes_count = (
                    select(func.count())
                    .where(DBReviewLike.review_id == DBReview.id)
                    .correlate(DBReview)
                    .scalar_subquery()
                )
                liked_by_me = exists().where(
                    DBReviewLike.review_id == DBReview.id,
                    DBReviewLike.user_id == current_user_id
                )
                results = session.execute(
                    select(
                        DBReview.id,
                        DBReview.rating,
                        DBReview.comment,
                        DBReview.has_spoiler_warning,
                        DBReview.created_at,
                        DBReview.parent_id,
                        DBReview.edited_at,
                        DBReview.user_id,
                        DBUser.username,
                        DBUser.profile_picture_path,
                        likes_count.label("likes"),
                        liked_by_me.label("liked_by_me")
                    )
                    .join(DBUser, DBUser.id == DBReview.user_id)
                    .where(
                        *target,
                        DBReview.comment != None,  # noqa: E711
                        # Masque à l'utilisateur ce qu'il a signalé (et les réponses à ces commentaires)
                        ~exists().where(
                            DBReviewReport.user_id == current_user_id,
                            DBReviewReport.review_id.in_([DBReview.id, DBReview.parent_id])
                        )
                    )
                    .order_by(DBReview.created_at.desc().nulls_last(), DBReview.id.desc())
                ).all()
                for result in results:
                    reviews.append(Review(
                        id=result.id,
                        rating=result.rating,
                        comment=result.comment,
                        isSpoiler=result.has_spoiler_warning,
                        user=UserInfo(username=result.username, picture=result.profile_picture_path),
                        movieId=0,
                        tvId=0,
                        tvEpisodeId=0,
                        userId=result.user_id,
                        createdAt=result.created_at,
                        likes=result.likes,
                        likedByMe=result.liked_by_me,
                        parentId=result.parent_id,
                        editedAt=result.edited_at
                    ))

        except Exception as e:
            print(e)

        return reviews

    def get_user_rating(self, media_id: int, user_id: str) -> int | None:
        """Note (sur 10) donnée par l'utilisateur à ce film, ou None."""
        return self._get_user_rating([DBReview.movie_id == media_id], user_id)

    def get_user_tv_rating(
        self, tv_id: int, season_number: int | None, episode_number: int | None, user_id: str
    ) -> int | None:
        """Note (sur 10) donnée par l'utilisateur à cette série / saison / épisode, ou None."""
        return self._get_user_rating(_tv_filter(tv_id, season_number, episode_number), user_id)

    @staticmethod
    def _get_user_rating(target: list, user_id: str) -> int | None:
        with SessionLocal() as session:
            return session.execute(
                select(DBReview.rating).where(
                    *target,
                    DBReview.user_id == user_id,
                    DBReview.rating != None  # noqa: E711
                ).limit(1)
            ).scalar_one_or_none()

    def toggle_like(self, review_id: int, user_id: str) -> dict:
        """Ajoute le like s'il n'existe pas, le retire sinon. Renvoie l'état et le total."""
        with SessionLocal() as session:
            if session.get(DBReview, review_id) is None:
                raise LookupError("Commentaire introuvable")

            removed = session.execute(
                delete(DBReviewLike).where(
                    DBReviewLike.review_id == review_id,
                    DBReviewLike.user_id == user_id
                )
            ).rowcount
            if not removed:
                session.execute(
                    pg_insert(DBReviewLike)
                    .values(review_id=review_id, user_id=user_id)
                    .on_conflict_do_nothing()
                )
            session.commit()

            likes = session.execute(
                select(func.count()).where(DBReviewLike.review_id == review_id)
            ).scalar_one()
        return {"liked": not removed, "likes": likes}

    def delete_review(self, review_id: int, user_id: str) -> None:
        """Supprime un commentaire de son auteur. Ses réponses, likes et signalements
        partent avec lui (ON DELETE CASCADE). La note n'est pas concernée."""
        with SessionLocal() as session:
            review = session.get(DBReview, review_id)
            if review is None or review.comment is None:
                raise LookupError("Commentaire introuvable")
            if str(review.user_id) != str(user_id):
                raise PermissionError("Tu ne peux supprimer que tes propres commentaires")
            session.execute(delete(DBReview).where(DBReview.id == review_id))
            session.commit()

    def update_review(self, review_id: int, user_id: str, comment: str, is_spoiler: bool) -> None:
        """Modifie le texte (et l'avertissement spoiler) d'un commentaire de son auteur."""
        comment = comment.strip()
        if not comment:
            raise ValueError("Le commentaire ne peut pas être vide")
        with SessionLocal() as session:
            review = session.get(DBReview, review_id)
            if review is None or review.comment is None:
                raise LookupError("Commentaire introuvable")
            if str(review.user_id) != str(user_id):
                raise PermissionError("Tu ne peux modifier que tes propres commentaires")
            review.comment = comment
            review.has_spoiler_warning = is_spoiler
            review.edited_at = datetime.now()
            session.commit()

    def report_review(self, review_id: int, user_id: str, reason: str) -> None:
        """Enregistre un signalement (un seul par utilisateur : les suivants sont ignorés)."""
        if reason not in REPORT_REASONS:
            raise ValueError("Motif de signalement invalide")
        with SessionLocal() as session:
            review = session.get(DBReview, review_id)
            if review is None or review.comment is None:
                raise LookupError("Commentaire introuvable")
            if str(review.user_id) == str(user_id):
                raise ValueError("Tu ne peux pas signaler ton propre commentaire")
            session.execute(
                pg_insert(DBReviewReport)
                .values(review_id=review_id, user_id=user_id, reason=reason)
                .on_conflict_do_nothing()
            )
            session.commit()

    def increment_counter(self) -> int:
        try:
            with SessionLocal() as session:
                stmt = (
                    update(DBMlTrainingCounter)
                    .values(new_ratings_count=DBMlTrainingCounter.new_ratings_count + 1)
                    .returning(DBMlTrainingCounter.new_ratings_count)
                    .execution_options(synchronize_session=False)
                )
                new_count = session.execute(stmt).scalar()
                session.commit()
                return new_count or 0
        except Exception as e:
            print(e)
            return 0

    def reset_counter(self) -> None:
        try:
            with SessionLocal() as session:
                stmt = update(DBMlTrainingCounter).values(
                    new_ratings_count=0,
                    last_trained_at=func.now(),
                ).execution_options(synchronize_session=False)
                session.execute(stmt)
                session.commit()
        except Exception as e:
            print(e)