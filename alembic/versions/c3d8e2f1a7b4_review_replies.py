"""review replies

Ajoute parent_id sur review : un commentaire peut répondre à un autre
(un seul niveau, comme Instagram). Les réponses sont supprimées avec leur parent.

Revision ID: c3d8e2f1a7b4
Revises: b7e4c1a9f2d3
Create Date: 2026-12-11 18:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'c3d8e2f1a7b4'
down_revision: Union[str, Sequence[str], None] = 'b7e4c1a9f2d3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('review', sa.Column('parent_id', sa.Integer(), nullable=True))
    op.create_foreign_key(
        'review_parent_id_fkey', 'review', 'review',
        ['parent_id'], ['id'], ondelete='CASCADE',
    )
    op.create_index('ix_review_parent_id', 'review', ['parent_id'])


def downgrade() -> None:
    """Downgrade schema. Attention : supprime les réponses."""
    op.execute("DELETE FROM review WHERE parent_id IS NOT NULL")
    op.drop_index('ix_review_parent_id', table_name='review')
    op.drop_constraint('review_parent_id_fkey', 'review', type_='foreignkey')
    op.drop_column('review', 'parent_id')
