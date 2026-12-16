from fastapi import APIRouter, HTTPException, Depends
from fastapi import UploadFile, File
from typing import List, Literal, Optional
from domain.interfaces.repositories.i_playlist_repository import IPlaylistRepository
from domain.interfaces.services.i_playlist_service import IPlaylistService
from domain.models.playlist import Playlist
from domain.models.movie import MediaItem
from repository.movie_repository import MovieRepository
from repository.playlist_repository import PlaylistRepository
from service.playlist_service import PlaylistService
from domain.models.playlist import PlaylistUpdateRequest, RuntimeResponse
from domain.models.playlist import ImportProvider
from api.auth.verify_auth_token import check_jwt_token
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

playlist_router = APIRouter(prefix="/playlists", tags=["Playlists"])

def get_playlist_service() -> IPlaylistService:
    repository: IPlaylistRepository = PlaylistRepository()
    movie_repository = MovieRepository()
    return PlaylistService(repository, movie_repository)

@playlist_router.post("/", response_model=bool)
async def create_playlist(playlist: Playlist, service: IPlaylistService = Depends(get_playlist_service)):
    success = service.create_playlist(playlist)
    if not success:
        raise HTTPException(status_code=400, detail="Erreur lors de la création de la playlist")
    return success

@playlist_router.delete("/{playlist_id}")
async def delete_playlist(playlist_id: str, service: IPlaylistService = Depends(get_playlist_service)):
    success = service.delete_playlist(playlist_id)
    if not success:
        raise HTTPException(status_code=404, detail="Playlist non trouvée ou erreur lors de la suppression")
    return success

@playlist_router.put("/{playlist_id}", response_model=bool)
async def update_playlist(
    playlist_id: str,
    playlist_update: PlaylistUpdateRequest,
    service: IPlaylistService = Depends(get_playlist_service)
):

    success = service.update_playlist(
        playlist_id,
        user_id=playlist_update.user_id,
        title=playlist_update.title,
        is_private=playlist_update.is_private
    )

    if not success:
        raise HTTPException(status_code=404, detail="Playlist non trouvée ou mise à jour échouée")
    return success

@playlist_router.get("/{playlist_id}", response_model=Optional[Playlist])
async def get_playlist_by_id(playlist_id: str, service: IPlaylistService = Depends(get_playlist_service)):
    playlist = service.get_playlist_by_id(playlist_id)
    if not playlist:
        raise HTTPException(status_code=404, detail="Playlist non trouvée")
    return playlist

@playlist_router.get("/user/{user_id}", response_model=List[Playlist])
async def get_playlists_by_user_id(user_id: str, service: IPlaylistService = Depends(get_playlist_service)):
    playlists = service.get_playlists_by_user_id(user_id)
    return playlists

@playlist_router.post("/{playlist_id}/media/{media_id}", response_model=bool)
async def add_media_to_playlist(
    playlist_id: str,
    media_id: int,
    media_type: Literal["movie", "tv"] = "movie",
    service: IPlaylistService = Depends(get_playlist_service)
):
    success = service.add_media_to_playlist(playlist_id, media_id, media_type)
    if not success:
        raise HTTPException(status_code=400, detail="Erreur lors de l'ajout du média à la playlist")
    return success

@playlist_router.get("/{playlist_id}/media_list", response_model=List[MediaItem])
async def get_media_in_playlist(
    playlist_id: str,
    service: IPlaylistService = Depends(get_playlist_service)
):
    media_list = service.get_media_in_playlist(playlist_id)
    if not media_list:
        raise HTTPException(status_code=404, detail="Aucun média trouvé dans cette playlist")
    return media_list

@playlist_router.delete("/{playlist_id}/media/{media_id}", response_model=bool)
async def remove_media_from_playlist(
    playlist_id: str,
    media_id: int,
    media_type: Literal["movie", "tv"] = "movie",
    service: IPlaylistService = Depends(get_playlist_service)
):
    try:
        success = service.remove_media_from_playlist(playlist_id, media_id, media_type)
        if not success:
            raise HTTPException(status_code=400, detail="Erreur lors de la suppression du média de la playlist")
        return success
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erreur interne du serveur : {str(e)}")

@playlist_router.get("/{playlist_id}/runtime", response_model=RuntimeResponse)
async def get_playlist_runtime(
    playlist_id: str,
    service: IPlaylistService = Depends(get_playlist_service)
):
    try:
        return service.get_movie_runtime_by_playlist_title(playlist_id)
    except HTTPException as e:
        raise e
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erreur serveur : {str(e)}")
    
@playlist_router.post("/import/{import_id}", response_model=bool)
async def add_file_to_historique(
    import_id: ImportProvider,
    service: IPlaylistService = Depends(get_playlist_service),
    user_id: str = Depends(check_jwt_token),
    file: UploadFile = File(...)
):
    """
    Add imported file to the playlist
    """
    success = service.add_file_to_historique(user_id, file, import_id.value)
    if not success:
        raise HTTPException(status_code=400, detail="Erreur lors de l'ajout du média à la playlist")
    return success
