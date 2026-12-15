from dataclasses import dataclass
from datetime import date

from fastapi import UploadFile, File
from pydantic import BaseModel, Field


class ProfileForm(BaseModel):
    model_config = { "extra": "forbid" }

    username: str | None = Field(None, max_length=50)
    is_private: bool | None = Field(default=None)
    history_private: bool | None = Field(default=None)
    adult_content: bool | None = Field(default=None)

@dataclass
class ProfileFiles:
    profile_picture: UploadFile | None = File(None)
    banner: UploadFile | None = File(None)


@dataclass(frozen=True)
class UserEditInfo:
    id: str
    username: str
    is_private: bool
    history_private: bool
    adult_content: bool
    birthdate: date