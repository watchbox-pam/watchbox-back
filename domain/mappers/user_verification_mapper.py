from domain.models.user import UserVerificationResult


def to_user_verification_result(row) -> UserVerificationResult:
    return UserVerificationResult(
        id=str(row.id),
        username=row.username
    )