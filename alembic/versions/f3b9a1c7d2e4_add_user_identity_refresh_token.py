"""add user_identity.refresh_token (révocation Sign in with Apple)

Revision ID: f3b9a1c7d2e4
Revises: a9d3f7b2c4e1
Create Date: 2026-12-08 10:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'f3b9a1c7d2e4'
down_revision: Union[str, Sequence[str], None] = 'a9d3f7b2c4e1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        'user_identity',
        sa.Column('refresh_token', sa.Text(), nullable=True,
                  comment='Apple : refresh token, révoqué à la suppression du compte')
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('user_identity', 'refresh_token')
