"""review comments and likes

Plusieurs commentaires par utilisateur et par film : la note reste unique
(ligne avec rating), chaque commentaire est une ligne sans rating.
Ajoute la table review_like.

Revision ID: b7e4c1a9f2d3
Revises: f3b9a1c7d2e4
Create Date: 2026-12-11 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'b7e4c1a9f2d3'
down_revision: Union[str, Sequence[str], None] = 'f3b9a1c7d2e4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.alter_column('review', 'rating', existing_type=sa.Integer(), nullable=True)

    op.drop_index('uq_review_user_movie', table_name='review',
                  postgresql_where=sa.text('movie_id IS NOT NULL'))
    op.create_index(
        'uq_review_user_movie_rating', 'review', ['user_id', 'movie_id'],
        unique=True, postgresql_where=sa.text('movie_id IS NOT NULL AND rating IS NOT NULL'),
    )

    op.create_table(
        'review_like',
        sa.Column('review_id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['review_id'], ['review.id'], name='review_like_review_id_fkey', ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['user.id'], name='review_like_user_id_fkey', ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('review_id', 'user_id', name='review_like_pkey'),
    )


def downgrade() -> None:
    """Downgrade schema.

    Attention : supprime les likes et les commentaires sans note
    (incompatibles avec l'ancien schéma).
    """
    op.drop_table('review_like')

    op.execute("DELETE FROM review WHERE rating IS NULL")
    op.drop_index('uq_review_user_movie_rating', table_name='review',
                  postgresql_where=sa.text('movie_id IS NOT NULL AND rating IS NOT NULL'))
    op.create_index(
        'uq_review_user_movie', 'review', ['user_id', 'movie_id'],
        unique=True, postgresql_where=sa.text('movie_id IS NOT NULL'),
    )

    op.alter_column('review', 'rating', existing_type=sa.Integer(), nullable=False)
