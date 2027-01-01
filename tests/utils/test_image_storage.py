import io

import pytest
from PIL import Image

from service.user_image_service import UserImageService
from utils.image_storage import AVATAR, BANNER, ImageStorage, InvalidImageError, process_image


def image_bytes(size=(1200, 900), fmt="JPEG", mode="RGB", exif_orientation=None):
    img = Image.new(mode, size, (200, 30, 30) if mode == "RGB" else (200, 30, 30, 0))
    out = io.BytesIO()
    kwargs = {}
    if exif_orientation:
        exif = Image.Exif()
        exif[0x0112] = exif_orientation
        kwargs["exif"] = exif.tobytes()
    img.save(out, fmt, **kwargs)
    return out.getvalue()


def test_avatar_carre_webp_sans_metadonnees():
    result = Image.open(io.BytesIO(process_image(image_bytes(exif_orientation=6), AVATAR)))
    assert result.format == "WEBP" and result.size == (400, 400)
    assert not result.getexif()


def test_banniere_et_png_transparent():
    result = Image.open(io.BytesIO(process_image(image_bytes((800, 800), "PNG", "RGBA"), BANNER)))
    assert result.size == (1500, 500) and result.mode == "RGB"


def test_refuse_ce_qui_n_est_pas_une_image():
    with pytest.raises(InvalidImageError):
        process_image(b"GIF89a pas vraiment", AVATAR)
    with pytest.raises(InvalidImageError):
        process_image(b"", AVATAR)
    gif = io.BytesIO()
    Image.new("RGB", (10, 10)).save(gif, "GIF")
    with pytest.raises(InvalidImageError):
        process_image(gif.getvalue(), AVATAR)


class FakeRepo:
    def __init__(self):
        self.paths = {"avatar": "default.png", "banner": None}

    def replace_image(self, user_id, kind, path):
        old, self.paths[kind] = self.paths[kind], path
        return old


def test_remplacement_supprime_l_ancienne_image_mais_jamais_default(tmp_path):
    storage, repo = ImageStorage(tmp_path), FakeRepo()
    (tmp_path / "default.png").write_bytes(b"x")
    service = UserImageService(repo, storage)

    first = service.upload("u1", "avatar", image_bytes())
    assert first.startswith("users/u1/avatar-") and (tmp_path / first).exists()
    assert (tmp_path / "default.png").exists()

    second = service.upload("u1", "avatar", image_bytes())
    assert second != first and not (tmp_path / first).exists() and (tmp_path / second).exists()

    service.remove("u1", "avatar")
    assert repo.paths["avatar"] is None and not (tmp_path / second).exists()


def test_ne_supprime_pas_les_fichiers_d_un_autre_utilisateur(tmp_path):
    storage = ImageStorage(tmp_path)
    other = storage.save("u2", AVATAR, b"data")
    storage.delete("u1", other)
    storage.delete("u1", "users/u1/../u2/" + other.split("/")[-1])
    assert (tmp_path / other).exists()


def test_identifiant_uuid_comme_le_renvoie_l_authentification(tmp_path):
    import uuid
    user = uuid.uuid4()
    repo = FakeRepo()
    service = UserImageService(repo, ImageStorage(tmp_path))
    first = service.upload(user, "banner", image_bytes())
    second = service.upload(user, "banner", image_bytes())   # remplace : supprime la première
    assert second.startswith(f"users/{user}/banner-")
    assert not (tmp_path / first).exists() and (tmp_path / second).exists()
    service.remove(user, "banner")
    assert not (tmp_path / second).exists()
