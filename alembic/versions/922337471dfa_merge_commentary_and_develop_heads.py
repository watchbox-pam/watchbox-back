"""merge commentary and develop heads

Revision ID: 922337471dfa
Revises: a4c9e7b2d5f1, ca1f868f6b76
Create Date: 2026-12-14 15:28:44.615270

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '922337471dfa'
down_revision: Union[str, Sequence[str], None] = ('a4c9e7b2d5f1', 'ca1f868f6b76')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass
