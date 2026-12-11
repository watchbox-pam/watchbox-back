from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional
from pydantic import BaseModel
from enum import Enum

@dataclass(frozen=True)
class Playlist:
    id: str
    user_id: str
    title: str
    is_private: bool = field(default=True)
    created_at: datetime = datetime

class PlaylistUpdateRequest(BaseModel):
    user_id: str
    title: Optional[str] = None
    is_private: Optional[bool] = None

class RuntimeResponse(BaseModel):
    total_runtime: int
    movie_count: int
    # Series of the playlist (the history gets one when an episode is watched)
    show_count: int = 0
    # Minutes spent on the watched episodes of these series
    show_runtime: int = 0

class ImportProvider(Enum):
    NETFLIX = "1"
    LETTERBOXD = "2"