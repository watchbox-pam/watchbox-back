"""review : notes et commentaires sur les séries, saisons et épisodes

Une review de série porte tv_id ; d'une saison, tv_id + season_number ;
d'un épisode, tv_id + season_number + episode_number (comme user_watched_episode).
Une seule note par utilisateur et par série / saison / épisode.

Revision ID: b7c3e9a1f5d2
Revises: 922337471dfa
Create Date: 2026-12-14 17:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'b7c3e9a1f5d2'
down_revision: Union[str, Sequence[str], None] = '922337471dfa'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('review', sa.Column('season_number', sa.Integer(), nullable=True))
    op.add_column('review', sa.Column('episode_number', sa.Integer(), nullable=True))
    op.create_index('ix_review_tv_id', 'review', ['tv_id'])
    # COALESCE : une note de série (saison/épisode NULL) doit aussi être unique
    op.create_index(
        'uq_review_user_tv_rating',
        'review',
        ['user_id', 'tv_id', sa.text('COALESCE(season_number, -1)'), sa.text('COALESCE(episode_number, -1)')],
        unique=True,
        postgresql_where=sa.text('tv_id IS NOT NULL AND rating IS NOT NULL'),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index('uq_review_user_tv_rating', table_name='review')
    op.drop_index('ix_review_tv_id', table_name='review')
    op.drop_column('review', 'episode_number')
    op.drop_column('review', 'season_number')
