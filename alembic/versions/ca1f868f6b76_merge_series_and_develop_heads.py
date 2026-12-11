"""merge series and develop heads

Revision ID: ca1f868f6b76
Revises: a9c4e1f7b2d3, f3b9a1c7d2e4
Create Date: 2026-12-11 17:22:53.881301

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'ca1f868f6b76'
down_revision: Union[str, Sequence[str], None] = ('a9c4e1f7b2d3', 'f3b9a1c7d2e4')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass
