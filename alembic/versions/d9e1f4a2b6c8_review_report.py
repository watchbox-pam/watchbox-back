"""review report

Table des signalements de commentaires (un signalement par utilisateur et par
commentaire). Supprimés avec le commentaire ou l'utilisateur.

Revision ID: d9e1f4a2b6c8
Revises: c3d8e2f1a7b4
Create Date: 2026-12-11 20:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'd9e1f4a2b6c8'
down_revision: Union[str, Sequence[str], None] = 'c3d8e2f1a7b4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'review_report',
        sa.Column('review_id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('reason', sa.String(length=30), nullable=False),
        sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['review_id'], ['review.id'], name='review_report_review_id_fkey', ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['user.id'], name='review_report_user_id_fkey', ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('review_id', 'user_id', name='review_report_pkey'),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table('review_report')
