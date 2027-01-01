"""Photos de profil et bannières : validation, redimensionnement et stockage sur le disque du serveur.

Chaque image envoyée est ré-encodée (on ne garde jamais le fichier d'origine) :
- l'orientation EXIF est appliquée puis toutes les métadonnées sont retirées (position GPS, appareil…) ;
- photo de profil : carré 400 x 400 ; bannière : 1500 x 500 (recadrage centré) ;
- format WebP qualité 80 : en général 20 à 60 Ko pour une photo, 60 à 150 Ko pour une bannière.

Les fichiers vont dans MEDIA_ROOT (variable d'environnement, par défaut ./media), sous
users/<id>/<type>-<aléa>.webp ; le nom change à chaque envoi, donc pas de souci de cache côté app.
Ils sont servis par FastAPI sous /media (voir api/server.py).
"""
import io
import os
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_UPLOAD_BYTES = 10 * 1024 * 1024          # 10 Mo à l'envoi (l'app compresse déjà)
MAX_PIXELS = 50_000_000                      # protège contre les « bombes de décompression »
ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP", "MPO"}   # MPO : JPEG de certains smartphones
WEBP_QUALITY = 80
BACKGROUND = (10, 30, 56)                    # fond #0A1E38 pour les PNG transparents


@dataclass(frozen=True)
class ImageKind:
    name: str
    size: tuple


AVATAR = ImageKind("avatar", (400, 400))
BANNER = ImageKind("banner", (1500, 500))


class InvalidImageError(ValueError):
    """Fichier refusé : pas une image, format non pris en charge, trop lourd ou trop grand."""


def media_root() -> Path:
    return Path(os.getenv("MEDIA_ROOT") or "media").resolve()


def process_image(data: bytes, kind: ImageKind) -> bytes:
    if not data:
        raise InvalidImageError("Le fichier est vide.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise InvalidImageError("L'image est trop lourde (10 Mo maximum).")
    try:
        with Image.open(io.BytesIO(data)) as probe:
            if probe.format not in ALLOWED_FORMATS:
                raise InvalidImageError("Format non pris en charge : envoie une image JPEG, PNG ou WebP.")
            if probe.width * probe.height > MAX_PIXELS:
                raise InvalidImageError("L'image est trop grande.")
            probe.verify()
        with Image.open(io.BytesIO(data)) as image:
            image = ImageOps.exif_transpose(image)
            if image.mode in ("RGBA", "LA", "P"):
                image = image.convert("RGBA")
                flat = Image.new("RGB", image.size, BACKGROUND)
                flat.paste(image, mask=image.getchannel("A"))
                image = flat
            else:
                image = image.convert("RGB")
            image = ImageOps.fit(image, kind.size, method=Image.Resampling.LANCZOS)
            out = io.BytesIO()
            image.save(out, "WEBP", quality=WEBP_QUALITY, method=6)   # sans exif : métadonnées retirées
            return out.getvalue()
    except InvalidImageError:
        raise
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        raise InvalidImageError("Le fichier n'est pas une image valide.")


class ImageStorage:
    def __init__(self, root: Optional[Path] = None):
        self.root = (root or media_root()).resolve()

    def save(self, user_id: str, kind: ImageKind, webp: bytes) -> str:
        user_id = str(user_id)
        relative = f"users/{user_id}/{kind.name}-{uuid.uuid4().hex[:12]}.webp"
        target = self.root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(".tmp")
        tmp.write_bytes(webp)
        tmp.replace(target)   # écriture atomique : jamais de fichier à moitié écrit servi
        return relative

    def delete(self, user_id: str, relative: Optional[str]) -> None:
        """Supprime une ancienne image de CET utilisateur (jamais default.png ni un autre dossier)."""
        user_id = str(user_id)
        if not relative or not relative.startswith(f"users/{user_id}/"):
            return
        target = (self.root / relative).resolve()
        if target.parent != (self.root / "users" / user_id).resolve():   # bloque « users/u1/../u2/… »
            return
        try:
            target.unlink()
        except FileNotFoundError:
            pass
