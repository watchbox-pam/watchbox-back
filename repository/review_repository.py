from datetime import datetime
from typing import List

from sqlalchemy import and_, delete, exists, func, insert, literal_column, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from domain.interfaces.repositories.i_review_repository import IReviewRepository
from domain.models.review import Review, UserInfo
from database.db import SessionLocal
from database.models import (
    MlTrainingCounter as DBMlTrainingCounter,
    Review as DBReview,
    ReviewLike as DBReviewLike,
    User as DBUser,
)


class ReviewRepository(IReviewRepository):
    def create_review(self, review: Review) -> bool:
        """Enregistre la note et/ou le commentaire d'un utilisateur.

        - La note est unique par utilisateur et par film : une nouvelle note remplace l'ancienne.
        - Chaque commentaire est une nouvelle ligne sans note : ils s'accumulent.

        Renvoie True si c'est une nouvelle note (pour le compteur de réentraînement).
        """
        comment = review.comment.strip() if review.comment else None
        if review.rating is None and not comment:
            raise ValueError("Une note ou un commentaire est requis")

        now = datetime.now()
        is_new_rating = False
        with SessionLocal() as session:
            if review.rating is not None:
                stmt = pg_insert(DBReview).values(
                    rating=review.rating,
                    comment=None,
                    has_spoiler_warning=False,
                    movie_id=review.movieId,
                    tv_id=review.tvId,
                    tv_episode_id=review.tvEpisodeId,
                    user_id=review.userId,
                    created_at=now
                )
                if review.movieId is not None:
                    stmt = stmt.on_conflict_do_update(
                        index_elements=["user_id", "movie_id"],
                        index_where=and_(DBReview.movie_id.isnot(None), DBReview.rating.isnot(None)),
                        set_={
                            "rating": stmt.excluded.rating,
                            "created_at": stmt.excluded.created_at,
                        },
                    )
                is_new_rating = session.execute(stmt.returning(literal_column("xmax = 0"))).scalar_one()

            if comment:
                parent_id = self._resolve_parent_id(session, review.parentId, review.movieId)
                session.execute(insert(DBReview).values(
                    parent_id=parent_id,
                    rating=None,
                    comment=comment,
                    has_spoiler_warning=review.isSpoiler,
                    movie_id=review.movieId,
                    tv_id=review.tvId,
                    tv_episode_id=review.tvEpisodeId,
                    user_id=review.userId,
                    created_at=now
                ))

            session.commit()
        return is_new_rating

    @staticmethod
    def _resolve_parent_id(session, parent_id: int | None, movie_id: int | None) -> int | None:
        """Vérifie le commentaire parent. Les réponses n'ont qu'un niveau (comme Instagram) :
        répondre à une réponse rattache au commentaire principal."""
        if parent_id is None:
            return None
        parent = session.get(DBReview, parent_id)
        if parent is None or parent.comment is None or parent.movie_id != movie_id:
            raise ValueError("Commentaire parent introuvable")
        return parent.parent_id or parent.id

    def get_reviews_by_media(self, media_id: int, current_user_id: str) -> List[Review]:
        """Commentaires d'un film (réponses incluses, avec parentId), du plus récent au plus ancien,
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
                        DBReview.user_id,
                        DBUser.username,
                        DBUser.profile_picture_path,
                        likes_count.label("likes"),
                        liked_by_me.label("liked_by_me")
                    )
                    .join(DBUser, DBUser.id == DBReview.user_id)
                    .where(
                        DBReview.movie_id == media_id,
                        DBReview.comment != None  # noqa: E711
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
                        parentId=result.parent_id
                    ))

        except Exception as e:
            print(e)

        return reviews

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