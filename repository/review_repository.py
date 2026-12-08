from datetime import datetime
from typing import List

from sqlalchemy import case, func, literal_column, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from domain.interfaces.repositories.i_review_repository import IReviewRepository
from domain.models.review import Review, UserInfo
from database.db import SessionLocal
from database.models import MlTrainingCounter as DBMlTrainingCounter, Review as DBReview, User as DBUser


class ReviewRepository(IReviewRepository):
    def create_review(self, review: Review) -> bool:
        stmt = pg_insert(DBReview).values(
            rating=review.rating,
            comment=review.comment,
            has_spoiler_warning=review.isSpoiler,
            movie_id=review.movieId,
            tv_id=review.tvId,
            tv_episode_id=review.tvEpisodeId,
            user_id=review.userId,
            created_at=datetime.now()
        )
        if review.movieId is not None:
            new_comment = stmt.excluded.comment.isnot(None)
            stmt = stmt.on_conflict_do_update(
                index_elements=["user_id", "movie_id"],
                index_where=DBReview.movie_id.isnot(None),
                set_={
                    "rating": func.coalesce(stmt.excluded.rating, DBReview.rating),
                    "comment": func.coalesce(stmt.excluded.comment, DBReview.comment),
                    "has_spoiler_warning": case((new_comment, stmt.excluded.has_spoiler_warning),
                                                else_=DBReview.has_spoiler_warning),
                    "created_at": stmt.excluded.created_at,
                },
            )
        with SessionLocal() as session:
            is_new = session.execute(stmt.returning(literal_column("xmax = 0"))).scalar_one()
            session.commit()
        return is_new

    def get_reviews_by_media(self, media_id: int) -> List[Review]:
        reviews = []
        try:
            with SessionLocal() as session:
                results = session.query(
                    DBReview.id,
                    DBReview.rating,
                    DBReview.comment,
                    DBReview.has_spoiler_warning,
                    DBUser.username,
                    DBUser.profile_picture_path
                ).join(DBUser, DBUser.id == DBReview.user_id).filter(
                    DBReview.movie_id == media_id,
                    DBReview.comment != None
                ).all()
                if results is not None:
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
                            userId="",
                            createdAt=""
                        ))

        except Exception as e:
            print(e)

        return reviews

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