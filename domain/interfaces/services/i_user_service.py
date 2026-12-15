from typing import Protocol, Optional

from domain.models.google_registration import GoogleRegistration
from domain.models.user import User, UserProfile
from domain.models.user_login import UserLogin
from domain.models.user_password import UserPassword
from domain.models.user_signup import UserSignup
from domain.models.user_verification import UserVerification


class IUserService(Protocol):
    def create_user(self, user: UserSignup) -> dict[str, str]:
        ...

    def get_user_by_username(self, username: str) -> Optional[User]:
        ...

    def get_user_by_email(self, email: str) -> Optional[User]:
        ...

    def login_user(self, user: UserLogin) -> dict:
        ...

    def get_user_profile(self, id: str, current_user_id: str) -> Optional[UserProfile]:
        ...

    def verify_user(self, user_verification: UserVerification) -> dict:
        ...

    def delete_user(self, user_id: str) -> bool:
        ...

    def send_password_reset_email(self, email: str) -> bool:
        ...

    def check_password_reset_token(self, password_reset_token: str) -> str:
        ...

    def reset_user_password(self, new_password: UserPassword) -> bool:
        ...

    def update_settings(self, user_id: str, adult_content: bool, is_private: bool, history_private: bool) -> bool:
        ...

    def get_password_reset_token(self, user_id: str) -> str:
        ...

    def login_with_google(self, id_token: str) -> dict:
        ...

    def register_with_google(self, registration: GoogleRegistration) -> dict:
        ...

    def login_with_apple(self, identity_token: str, nonce: str, given_name: Optional[str] = None,
                         authorization_code: Optional[str] = None) -> dict:
        ...

    def register_with_apple(self, registration: GoogleRegistration) -> dict:
        ...

    def follow_user(self, user_id: str, id_to_follow: str) -> bool:
        ...

    def get_user_relations(self, user_id: str, current_user_id: str):
        ...
