from domain.models.user import UserRelationSummary


def to_relation_summary(row) -> UserRelationSummary:
    return UserRelationSummary(
        id=str(row.id),
        username=row.username,
        profile_picture_path=row.profile_picture_path,
        followed_at=row.followed_at,
        is_followed=row.is_followed
    )