from typing import Optional, List, Protocol
from fastapi import UploadFile


from domain.models.movie import MediaItem
from domain.models.playlist import Playlist
from domain.models.playlist_media import PlaylistMedia


class IPlaylistRepository(Protocol):
    def create_playlist(self, playlist: Playlist) -> bool:
        ...

    def create_playlist_on_register(self, user_id: str) -> List[Playlist]:
        ...

    def delete_playlist(self, playlist_id: str) -> bool:
        ...

    def update_playlist(self, playlist_id: str, title: Optional[str] = None, is_private: Optional[bool] = None) -> bool:
        ...

    def get_playlist_by_id(self, playlist_id: str) -> Optional[Playlist]:
        ...

    def get_playlist_medias(self, playlist_id: str) -> Optional[List[PlaylistMedia]]:
        ...

    def get_playlists_by_user_id(self, user_id: str) -> List[Playlist]:
        ...

    def add_media_to_playlist(self, playlist_id: str, media_id: int, media_type: str = "movie") -> bool:
        ...

    def touch_media_in_playlist(self, playlist_id: str, media_id: int) -> bool:
        ...

    def media_exists_in_playlist(self, playlist_id: str, media_id: int, media_type: str = "movie") -> bool:
        ...

    def get_media_in_playlist(self, playlist_id: str) -> List[MediaItem]:
        ...

    def get_watched_tv_runtime(self, playlist_id: str) -> int:
        ...

    def remove_media_from_playlist(self, playlist_id: str, media_id: int, media_type: str = "movie") -> bool:
        ...

    def add_file_to_historique(self, user_id: str, file: UploadFile, import_id: str) -> bool:
        ...