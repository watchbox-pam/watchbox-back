from dataclasses import dataclass
from datetime import datetime

from pydantic import UUID4


@dataclass(frozen=True)
class UserInfo:
    username: str
    picture: str

@dataclass(frozen=True)
class Review:
    id: str
    rating: int | None
    comment: str | None
    isSpoiler: bool
    movieId: int | None
    tvId: int | None
    tvEpisodeId: int | None
    userId: UUID4
    createdAt: datetime
    user: UserInfo | None
    likes: int = 0
    likedByMe: bool = False
    # Id du commentaire auquel on répond (None = commentaire principal)
    parentId: int | None = None
    # Date de la dernière modification du texte (None = jamais modifié)
    editedAt: datetime | None = None
    # Saison / épisode de la série tvId (None = review de la série ou de la saison)
    seasonNumber: int | None = None
    episodeNumber: int | None = None
