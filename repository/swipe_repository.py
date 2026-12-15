from datetime import datetime

from sqlalchemy import insert, select

from database.db import SessionLocal
from database.models import Review as DBReview, Swipe as DBSwipe

DIRECTION_TO_RATING = {"like": 8, "dislike": 2}


class SwipeRepository:
    def create_swipe(self, user_id: str, movie_id: int, direction: str) -> dict:
        try:
            with SessionLocal() as session:
                existing = session.execute(
                    select(DBSwipe.id).where(
                        DBSwipe.user_id == user_id,
                        DBSwipe.movie_id == movie_id
                    )
                ).first()

                if existing:
                    return {"is_duplicate": True}

                session.execute(insert(DBSwipe).values(
                    user_id=user_id,
                    movie_id=movie_id,
                    direction=direction,
                    created_at=datetime.now()
                ))

                if direction in DIRECTION_TO_RATING:
                    session.execute(insert(DBReview).values(
                        rating=DIRECTION_TO_RATING[direction],
                        comment=None,
                        has_spoiler_warning=False,
                        movie_id=movie_id,
                        tv_id=None,
                        tv_episode_id=None,
                        user_id=user_id,
                        created_at=datetime.now()
                    ))

                session.commit()
                return {"is_duplicate": False}
        except Exception as e:
            print(e)
            return {"is_duplicate": False, "error": str(e)}