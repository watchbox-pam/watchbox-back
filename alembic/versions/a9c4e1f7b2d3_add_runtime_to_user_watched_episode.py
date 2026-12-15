"""add runtime to user_watched_episode

Revision ID: a9c4e1f7b2d3
Revises: f2b7d9c3a1e4
Create Date: 2026-12-11 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a9c4e1f7b2d3'
down_revision: Union[str, Sequence[str], None] = 'f2b7d9c3a1e4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Durée de l'épisode (minutes, TMDB) enregistrée quand il est marqué vu :
    # le temps passé sur les séries se calcule sans rappeler TMDB.
    op.add_column('user_watched_episode', sa.Column('runtime', sa.Integer(), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('user_watched_episode', 'runtime')
