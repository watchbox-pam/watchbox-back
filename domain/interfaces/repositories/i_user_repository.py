from typing import Protocol, Optional

from domain.models.user_password import UserPassword
from domain.models.user_signup import UserSignup
from domain.models.user import User, UserRelationSummary, UserProfile, UserVerificationResult
from domain.models.user_verification import UserVerification


class IUserRepository(Protocol):
    def create_user(self, user: UserSignup, password_reset_token: str, verification_code: str, verification_code_token: str) -> bool:
        ...

    def get_user_by_username(self, username: str) -> Optional[User]:
        ...

    def get_user_by_email(self, email: str) -> Optional[User]:
        ...

    def get_user_by_id(self, id: str) -> Optional[User]:
        ...

    def get_user_profile(self, id: str, current_user_id: str) -> Optional[UserProfile]:
        ...

    def verify_user_by_code(self, user_verification: UserVerification) -> UserVerificationResult:
        ...

    def update_verification_status(self, id: str) -> bool:
        ...

    def delete_user(self, user_id: str) -> bool:
        ...

    def check_password_reset_token(self, password_reset_token: str) -> str:
        ...

    def update_user_password(self, new_password: UserPassword) -> bool:
        ...

    def update_settings(self, user_id: str, adult_content: bool, is_private: bool, history_private: bool) -> bool:
        ...

    def get_password_reset_token(self, user_id: str) -> str:
        ...

    def get_user_by_provider_identity(self, provider: str, provider_user_id: str) -> Optional[User]:
        ...

    def get_user_by_email_insensitive(self, email: str) -> Optional[User]:
        ...

    def country_exists(self, iso: str) -> bool:
        ...

    def create_external_user(self, user_id: str, username: str, email: str, birthdate, country: str,
                             provider: str, provider_user_id: str, password_reset_token: str,
                             provider_refresh_token: Optional[str] = None) -> bool:
        ...

    def link_identity(self, user_id: str, provider: str, provider_user_id: str, secure_unverified_account: bool,
                      refresh_token: Optional[str] = None) -> bool:
        ...

    def save_identity_refresh_token(self, provider: str, provider_user_id: str, refresh_token: str) -> None:
        ...

    def get_identity_refresh_token(self, user_id: str, provider: str) -> Optional[str]:
        ...

    def update_last_connection(self, user_id: str) -> None:
        ...


    def follow_user(self, current_user_id: str, user_id_to_follow: str) -> bool:
        ...

    def get_followers(self, user_id: str, current_user_id: str) -> list[UserRelationSummary]:
        ...

    def get_following(self, user_id: str, current_user_id: str) -> list[UserRelationSummary]:
        ...