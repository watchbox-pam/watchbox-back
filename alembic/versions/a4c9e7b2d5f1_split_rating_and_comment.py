"""split rating and comment

Avant b7e4c1a9f2d3, une même ligne review portait à la fois la note et le
commentaire. Le nouveau modèle sépare les deux : une ligne « note » (rating,
sans commentaire) et une ou plusieurs lignes « commentaire » (sans rating).

Chaque ancienne ligne qui a une note ET un commentaire est séparée en deux.
La ligne d'origine garde son id et devient le commentaire, pour que les likes,
réponses et signalements qui y sont rattachés restent sur le commentaire.
Une nouvelle ligne est créée pour la note.

Revision ID: a4c9e7b2d5f1
Revises: e2f5a8c1d3b7
Create Date: 2026-12-14 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op


revision: str = 'a4c9e7b2d5f1'
down_revision: Union[str, Sequence[str], None] = 'e2f5a8c1d3b7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Lignes à séparer : note + commentaire non vide, hors réponses
    op.execute("""
        CREATE TEMPORARY TABLE review_split ON COMMIT DROP AS
        SELECT id, user_id, rating, movie_id, tv_id, tv_episode_id, created_at
        FROM review
        WHERE rating IS NOT NULL
          AND comment IS NOT NULL AND btrim(comment) <> ''
          AND parent_id IS NULL
    """)

    # La ligne d'origine devient le commentaire (on retire la note d'abord,
    # sinon l'index unique uq_review_user_movie_rating bloque l'insertion)
    op.execute("""
        UPDATE review r
        SET rating = NULL
        FROM review_split s
        WHERE r.id = s.id
    """)

    # Nouvelle ligne « note », sans commentaire
    op.execute("""
        INSERT INTO review (user_id, rating, comment, has_spoiler_warning,
                            movie_id, tv_id, tv_episode_id, parent_id, edited_at, created_at)
        SELECT user_id, rating, NULL, false,
               movie_id, tv_id, tv_episode_id, NULL, NULL, created_at
        FROM review_split
    """)

    # Anciennes lignes avec une note et un commentaire vide : on garde seulement la note
    op.execute("""
        UPDATE review
        SET comment = NULL, has_spoiler_warning = false
        WHERE rating IS NOT NULL AND comment IS NOT NULL AND btrim(comment) = ''
    """)


def downgrade() -> None:
    """Downgrade schema.

    Rien à faire : on ne peut plus savoir quelles lignes « note » et
    « commentaire » formaient une seule ligne avant la migration.
    Le downgrade de b7e4c1a9f2d3 supprime de toute façon les commentaires sans note.
    """
    pass
