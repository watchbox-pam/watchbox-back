from typing import Optional

from sqlalchemy import select, update

from database.db import SessionLocal
from database.models import User as DBUser

COLUMNS = {"avatar": DBUser.profile_picture_path, "banner": DBUser.banner_path}


class UserImageRepository:
    def replace_image(self, user_id: str, kind: str, path: Optional[str]) -> Optional[str]:
        """Enregistre le nouveau chemin et renvoie l'ancien (pour supprimer le fichier)."""
        column = COLUMNS[kind]
        with SessionLocal() as session:
            old = session.execute(select(column).where(DBUser.id == user_id)).scalar_one_or_none()
            session.execute(update(DBUser).where(DBUser.id == user_id).values({column.key: path}))
            session.commit()
            return old
