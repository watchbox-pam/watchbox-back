"""merge heads

Revision ID: 5001fc9e6ae3
Revises: 41b7d3acada8, c7e2a9d41b80
Create Date: 2026-11-18 18:50:59.515703

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '5001fc9e6ae3'
down_revision: Union[str, Sequence[str], None] = ('41b7d3acada8', 'c7e2a9d41b80')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass
