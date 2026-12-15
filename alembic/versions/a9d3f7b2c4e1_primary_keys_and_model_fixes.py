"""merge heads + primary keys on every table, model fixes

- merges the two open heads (5001fc9e6ae3 and dc145e6e1bf1)
- surrogate identity "id" on the polymorphic link tables (credit, playlist_media, media_*)
- primary key on review (existing identity id), follower and friend (when it still exists)
- creates the follower table when it does not exist (no earlier migration creates it)
- every step is skipped when already applied (this DB was partly changed by hand)
- tv_episode.tv_id gets its missing foreign key
- tv.revenue integer -> bigint (same as movie.revenue)
- media_language.language_id NOT NULL
- user.banner_path comment: accent fix (bannière)

Revision ID: a9d3f7b2c4e1
Revises: 5001fc9e6ae3, dc145e6e1bf1
Create Date: 2026-12-07 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a9d3f7b2c4e1'
down_revision: Union[str, Sequence[str], None] = ('5001fc9e6ae3', 'dc145e6e1bf1')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Tables that get a surrogate identity primary key
SURROGATE_ID_TABLES = [
    'credit',
    'playlist_media',
    'media_keyword',
    'media_language',
    'media_media_provider',
    'media_production_company',
    'media_production_country',
]


def _has_table(inspector, table: str) -> bool:
    return table in inspector.get_table_names()


def _has_column(inspector, table: str, column: str) -> bool:
    return any(c['name'] == column for c in inspector.get_columns(table))


def _has_pk(inspector, table: str) -> bool:
    return bool(inspector.get_pk_constraint(table).get('constrained_columns'))


def _has_fk(inspector, table: str, name: str) -> bool:
    return any(fk['name'] == name for fk in inspector.get_foreign_keys(table))


def _dedupe_pairs(table: str) -> None:
    op.execute(f"""
        DELETE FROM {table} a USING {table} b
        WHERE a.ctid > b.ctid AND a.sender_id = b.sender_id AND a.receiver_id = b.receiver_id
    """)


def upgrade() -> None:
    """Upgrade schema.

    Every step checks the real state of the database first, because some of these
    changes may already have been applied by hand (friend dropped, follower created, ...).
    """
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    # 1) Surrogate ids (existing rows are backfilled automatically by PostgreSQL)
    for table in SURROGATE_ID_TABLES:
        if _has_column(inspector, table, 'id'):
            continue
        op.add_column(
            table,
            sa.Column('id', sa.Integer(), sa.Identity(always=True, start=1, increment=1, minvalue=1, maxvalue=2147483647, cycle=False, cache=1), nullable=False),
        )
        if not _has_pk(inspector, table):
            op.create_primary_key(f'{table}_pkey', table, ['id'])

    # 2) review already has an identity "id", it only lacked the primary key
    if not _has_pk(inspector, 'review'):
        op.create_primary_key('review_pkey', 'review', ['id'])

    # 3) friend / follower: composite PK (exact duplicate pairs are removed first).
    #    friend may have been dropped (replaced by follower); follower may not exist yet
    #    because no earlier migration creates it.
    if _has_table(inspector, 'friend') and not _has_pk(inspector, 'friend'):
        _dedupe_pairs('friend')
        op.create_primary_key('friend_pkey', 'friend', ['sender_id', 'receiver_id'])

    if not _has_table(inspector, 'follower'):
        op.create_table(
            'follower',
            sa.Column('sender_id', sa.Uuid(), nullable=False),
            sa.Column('receiver_id', sa.Uuid(), nullable=False),
            sa.Column('followed_at', sa.DateTime(), server_default=sa.text('now()'), nullable=False),
            sa.ForeignKeyConstraint(['receiver_id'], ['user.id'], name='follower_receiver_id_fkey'),
            sa.ForeignKeyConstraint(['sender_id'], ['user.id'], name='follower_sender_id_fkey'),
            sa.PrimaryKeyConstraint('sender_id', 'receiver_id', name='follower_pkey'),
        )
    elif not _has_pk(inspector, 'follower'):
        _dedupe_pairs('follower')
        op.create_primary_key('follower_pkey', 'follower', ['sender_id', 'receiver_id'])

    # 4) tv_episode.tv_id: missing foreign key (orphans are set to NULL first)
    if not _has_fk(inspector, 'tv_episode', 'tv_episode_tv_id_fkey'):
        op.execute("UPDATE tv_episode SET tv_id = NULL WHERE tv_id IS NOT NULL AND tv_id NOT IN (SELECT id FROM tv)")
        op.create_foreign_key('tv_episode_tv_id_fkey', 'tv_episode', 'tv', ['tv_id'], ['id'])

    # 5) tv.revenue: integer -> bigint
    op.alter_column('tv', 'revenue', existing_type=sa.Integer(), type_=sa.BigInteger(), existing_nullable=True)

    # 6) media_language.language_id: a link row without a language is meaningless
    op.execute("DELETE FROM media_language WHERE language_id IS NULL")
    op.alter_column('media_language', 'language_id', existing_type=sa.String(), nullable=False)

    # 7) comment typo kept in sync with the model (banniere -> bannière)
    op.alter_column(
        'user', 'banner_path',
        existing_type=sa.String(length=256), existing_nullable=True,
        comment="Chemin vers la bannière de l'utilisateur",
    )


def downgrade() -> None:
    """Downgrade schema.

    The follower table is NOT dropped (it may have existed before this migration),
    only its primary key is.
    """
    op.alter_column(
        'user', 'banner_path',
        existing_type=sa.String(length=256), existing_nullable=True,
        existing_comment="Chemin vers la bannière de l'utilisateur",
        comment="Chemin vers la banniere de l'utilisateur",
    )
    op.alter_column('media_language', 'language_id', existing_type=sa.String(), nullable=True)
    op.alter_column('tv', 'revenue', existing_type=sa.BigInteger(), type_=sa.Integer(), existing_nullable=True)
    op.drop_constraint('tv_episode_tv_id_fkey', 'tv_episode', type_='foreignkey')
    op.drop_constraint('follower_pkey', 'follower', type_='primary')
    if 'friend' in sa.inspect(op.get_bind()).get_table_names():
        op.drop_constraint('friend_pkey', 'friend', type_='primary')
    op.drop_constraint('review_pkey', 'review', type_='primary')
    for table in reversed(SURROGATE_ID_TABLES):
        op.drop_constraint(f'{table}_pkey', table, type_='primary')
        op.drop_column(table, 'id')
