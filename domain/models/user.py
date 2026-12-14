import uuid
from dataclasses import dataclass
from datetime import date, datetime
from typing import List

from domain.models.follower import Follower


@dataclass(frozen=True)
class User:
    id: str
    username: str
    email: str
    password: str
    salt: str
    country_iso: str
    birthdate: date
    profile_picture_path: str
    banner_path: str
    is_private: bool
    history_private: bool
    adult_content: bool
    is_verified: bool
    verification_code: str
    verification_code_token: str
    password_reset_token: str
    last_connection: datetime
    created_at: datetime
    following: List[Follower]
    followers: List[Follower]


@dataclass(frozen=True)
class UserVerificationResult:
    id: uuid.UUID
    username: str


@dataclass(frozen=True)
class UserSearchResult:
    id: uuid.UUID
    username: str
    profile_picture_path: str


@dataclass(frozen=True)
class UserRelationSummary:
    id: uuid.UUID
    username: str
    profile_picture_path: str
    followed_at: datetime
    is_followed: bool



@dataclass(frozen=True)
class UserProfile:
    id: uuid.UUID
    username: str
    email: str | None
    country: str
    profile_picture_path: str
    banner_path: str
    is_private: bool
    history_private: bool
    adult_content: bool
    birthdate: date | None
    last_connection: datetime
    created_at: datetime
    is_followed: bool = False