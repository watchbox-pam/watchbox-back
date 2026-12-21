"""Couverture des données utiles au chat : combien de films ont acteurs, réalisateur et mots-clés ?

Usage (depuis la racine du back) :  python scripts/llm_coverage.py
Lecture seule.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import text  # noqa: E402

from database.db import engine  # noqa: E402

# Films qui comptent vraiment : ceux présents dans l'historique d'au moins un utilisateur
USED = """
    SELECT movie_id FROM review WHERE movie_id IS NOT NULL
    UNION SELECT movie_id FROM playlist_media WHERE movie_id IS NOT NULL
    UNION SELECT movie_id FROM swipe WHERE movie_id IS NOT NULL
"""

QUERY = """
WITH scope AS ({scope})
SELECT
    count(*) AS films,
    count(*) FILTER (WHERE EXISTS (SELECT 1 FROM credit c WHERE c.movie_id = s.id AND c.type = 1 AND c."order" < 10)) AS avec_acteurs,
    count(*) FILTER (WHERE EXISTS (SELECT 1 FROM credit c WHERE c.movie_id = s.id AND c.job_id = 537)) AS avec_realisateur,
    count(*) FILTER (WHERE EXISTS (SELECT 1 FROM media_keyword k WHERE k.movie_id = s.id)) AS avec_mots_cles,
    count(*) FILTER (WHERE EXISTS (SELECT 1 FROM movie_movie_genre g WHERE g.movie_id = s.id)) AS avec_genres
FROM scope s
"""


def show(label: str, row) -> None:
    films = row.films or 1
    print(f"\n{label} : {row.films} films")
    for name in ("avec_acteurs", "avec_realisateur", "avec_mots_cles", "avec_genres"):
        value = getattr(row, name)
        print(f"  {name:<18} {value:>7}  ({100 * value / films:5.1f} %)")


with engine.connect() as conn:
    show("Catalogue complet", conn.execute(text(QUERY.format(scope="SELECT id FROM movie"))).one())
    show("Films vus/notés par les utilisateurs",
         conn.execute(text(QUERY.format(scope=f"SELECT DISTINCT movie_id AS id FROM ({USED}) u"))).one())
