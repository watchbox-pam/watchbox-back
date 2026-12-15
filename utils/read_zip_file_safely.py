import io
import zipfile
from fastapi import HTTPException

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_UNCOMPRESSED_BYTES = 20 * 1024 * 1024
MAX_RATIO = 100

def read_zip_member_safely(zf: zipfile.ZipFile, name: str) -> io.BytesIO:
    try:
        info = zf.getinfo(name)
    except KeyError:
        raise HTTPException(status_code=400, detail=f"Le fichier zip ne contient pas '{name}'.")

    if info.file_size > MAX_UNCOMPRESSED_BYTES:
        raise HTTPException(status_code=400, detail="Le fichier est trop volumineux.")
    if info.compress_size and info.file_size / info.compress_size > MAX_RATIO:
        raise HTTPException(status_code=400, detail="Taux de compression suspect.")

    with zf.open(info) as f:
        data = f.read(MAX_UNCOMPRESSED_BYTES + 1)   # hard cap, regardless of headers
    if len(data) > MAX_UNCOMPRESSED_BYTES:
        raise HTTPException(status_code=400, detail="Le fichier est trop volumineux.")
    return io.BytesIO(data)