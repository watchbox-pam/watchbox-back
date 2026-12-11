"""review edited_at

Date de dernière modification d'un commentaire (NULL = jamais modifié),
pour afficher « (modifié) » dans l'app.

Revision ID: e2f5a8c1d3b7
Revises: d9e1f4a2b6c8
Create Date: 2026-12-11 23:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'e2f5a8c1d3b7'
down_revision: Union[str, Sequence[str], None] = 'd9e1f4a2b6c8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('review', sa.Column('edited_at', sa.DateTime(), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('review', 'edited_at')
