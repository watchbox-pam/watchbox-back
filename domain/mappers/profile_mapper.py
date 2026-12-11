from domain.models.user import UserProfile


def to_profile(current_user_id: str, row) -> UserProfile:

    return UserProfile(
        id=str(row.id),
        username=row.username,
        email=row.email if row.id == current_user_id else None,
        profile_picture_path=row.profile_picture_path,
        banner_path=row.banner_path,
        country=row.country_iso,
        is_private=row.is_private,
        adult_content=row.adult_content,
        history_private=row.history_private,
        birthdate=row.birthdate if row.id == current_user_id else None,
        last_connection=row.last_connection,
        created_at=row.created_at,
        is_followed=row.is_followed
    )