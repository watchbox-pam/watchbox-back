"""add user_watched_episode table

Revision ID: f2b7d9c3a1e4
Revises: dc145e6e1bf1
Create Date: 2026-12-11 10:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'f2b7d9c3a1e4'
down_revision: Union[str, Sequence[str], None] = 'dc145e6e1bf1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Pas de clé étrangère vers tv : les séries viennent de TMDB et ne sont pas en base.
    # La clé primaire (user_id, tv_id, ...) sert aussi d'index pour « les épisodes vus d'une série ».
    op.create_table(
        'user_watched_episode',
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('tv_id', sa.Integer(), nullable=False),
        sa.Column('season_number', sa.Integer(), nullable=False),
        sa.Column('episode_number', sa.Integer(), nullable=False),
        sa.Column('watched_at', sa.DateTime(), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['user.id'], name='user_watched_episode_user_id_fkey', ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('user_id', 'tv_id', 'season_number', 'episode_number', name='user_watched_episode_pkey'),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table('user_watched_episode')
