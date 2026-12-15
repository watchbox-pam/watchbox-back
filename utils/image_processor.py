import io, uuid
from pathlib import Path
from PIL import Image, ImageOps
from starlette.exceptions import HTTPException

MEDIA_ROOT = Path("/var/www/media")
SIZES = {"avatar": (512, 512), "banner": (1500, 500)}

def process_image(data: bytes, kind: str) -> bytes:
    try:
        Image.open(io.BytesIO(data)).verify() # vérifie que c'est une vraie image
        img = Image.open(io.BytesIO(data))
    except Exception:
        raise HTTPException(400, "Image invalide")

    img = ImageOps.exif_transpose(img).convert("RGB")   # corrige l'orientation
    img = ImageOps.fit(img, SIZES[kind])                # recadre + redimensionne
    out = io.BytesIO()
    img.save(out, "WEBP", quality=82)           # ré-encodage = EXIF/GPS supprimés
    return out.getvalue()


def upload_image(data: bytes, kind: str):
    folder = MEDIA_ROOT / kind
    folder.mkdir(parents=True, exist_ok=True)
    filename = f"{uuid.uuid4().hex}.webp"
    (folder / filename).write_bytes(data)

    # Supprime l'ancienne image
    #old =
