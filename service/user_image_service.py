from typing import Optional

from repository.user_image_repository import UserImageRepository
from utils.image_storage import AVATAR, BANNER, ImageStorage, process_image

KINDS = {"avatar": AVATAR, "banner": BANNER}


class UserImageService:
    def __init__(self, repository: UserImageRepository, storage: ImageStorage):
        self.repository = repository
        self.storage = storage

    def upload(self, user_id: str, kind: str, data: bytes) -> str:
        """Redimensionne, enregistre, met à jour l'utilisateur, puis supprime l'ancienne image."""
        user_id = str(user_id)   # check_jwt_token renvoie un UUID
        image_kind = KINDS[kind]
        path = self.storage.save(user_id, image_kind, process_image(data, image_kind))
        try:
            old = self.repository.replace_image(user_id, kind, path)
        except Exception:
            self.storage.delete(user_id, path)   # la base n'a pas suivi : pas de fichier orphelin
            raise
        self.storage.delete(user_id, old)
        return path

    def remove(self, user_id: str, kind: str) -> None:
        user_id = str(user_id)
        old: Optional[str] = self.repository.replace_image(user_id, kind, None)
        self.storage.delete(user_id, old)
