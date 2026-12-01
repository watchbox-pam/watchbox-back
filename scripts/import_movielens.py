"""Importe le jeu de données MovieLens (ml-latest-small) dans la base LOCALE, pour mesurer la reco.

Chaque utilisateur MovieLens devient un faux utilisateur Watchbox, créé comme à l'inscription
(playlists Favoris / Historique / Watchlist), avec ses notes en reviews et les films notés dans
son Historique : la reco le voit exactement comme un vrai utilisateur.
Seules les notes sur des films déjà présents en base sont importées (lien MovieLens -> TMDB via
links.csv). Note MovieLens /5 -> note Watchbox /10.

Les faux utilisateurs sont reconnaissables (pseudo "ml_<id>", email "@movielens.local"), non
vérifiés (connexion impossible), et supprimables d'un coup avec --delete.

À NE JAMAIS LANCER EN PROD. Les données MovieLens ne doivent pas être commitées (licence GroupLens :
pas de redistribution), le script les télécharge à chaque lancement.

Usage (depuis la racine de watchbox-back) :
    python -m scripts.import_movielens            # importe
    python -m scripts.import_movielens --delete   # supprime tout ce qui a été importé
"""
import argparse
import csv
import datetime
import io
import os
import secrets
import sys
import uuid
import zipfile
from collections import defaultdict

import requests
from sqlalchemy import delete, insert, select

from database.db import SessionLocal
from database.models import Movie as DBMovie, Playlist as DBPlaylist, User as DBUser, t_playlist_media, t_review

DATASET_URL = "https://files.grouplens.org/datasets/movielens/ml-latest-small.zip"
EMAIL_DOMAIN = "@movielens.local"
# MovieLens ne donne pas l'âge : date fixe, ce qui fausse seulement le bonus "Nostalgie"
BIRTHDATE = datetime.date(1990, 1, 1)
DEFAULT_PLAYLISTS = ("Favoris", "Historique", "Watchlist")


def download_dataset() -> dict:
    archive = zipfile.ZipFile(io.BytesIO(requests.get(DATASET_URL, timeout=60).content))
    read = lambda name: list(csv.DictReader(io.TextIOWrapper(archive.open(f"ml-latest-small/{name}"), encoding="utf-8")))
    return {"links": read("links.csv"), "ratings": read("ratings.csv")}


def delete_imported() -> None:
    with SessionLocal() as session:
        user_ids = select(DBUser.id).where(DBUser.email.endswith(EMAIL_DOMAIN))
        playlist_ids = select(DBPlaylist.id).where(DBPlaylist.user_id.in_(user_ids))
        session.execute(delete(t_playlist_media).where(t_playlist_media.c.playlist_id.in_(playlist_ids)))
        session.execute(delete(DBPlaylist).where(DBPlaylist.user_id.in_(user_ids)))
        session.execute(delete(t_review).where(t_review.c.user_id.in_(user_ids)))
        deleted = session.execute(delete(DBUser).where(DBUser.email.endswith(EMAIL_DOMAIN))).rowcount
        session.commit()
    print(f"{deleted} utilisateurs MovieLens supprimés (avec leurs playlists et reviews)")


def import_dataset() -> None:
    with SessionLocal() as session:
        if session.execute(select(DBUser.id).where(DBUser.email.endswith(EMAIL_DOMAIN)).limit(1)).first():
            print("MovieLens est déjà importé. Lance d'abord --delete pour réimporter.")
            return
        our_movies = set(session.execute(select(DBMovie.id)).scalars())

    print("Téléchargement de MovieLens…")
    data = download_dataset()
    tmdb_of = {row["movieId"]: int(row["tmdbId"]) for row in data["links"] if row["tmdbId"]}

    # Plusieurs films MovieLens peuvent pointer vers le même film TMDB : une seule note par
    # (utilisateur, film), la plus récente
    latest = {}
    for row in data["ratings"]:
        movie_id = tmdb_of.get(row["movieId"])
        if movie_id in our_movies:
            rated_at = datetime.datetime.fromtimestamp(int(row["timestamp"]))
            key = (row["userId"], movie_id)
            if key not in latest or rated_at > latest[key][1]:
                latest[key] = (round(float(row["rating"]) * 2), rated_at)
    ratings_by_user = defaultdict(list)
    for (ml_user_id, movie_id), (rating, rated_at) in latest.items():
        ratings_by_user[ml_user_id].append((movie_id, rating, rated_at))

    users, playlists, reviews, history = [], [], [], []
    for ml_user_id, ratings in ratings_by_user.items():
        user_id = uuid.uuid4()
        users.append({
            "id": user_id,
            "username": f"ml_{ml_user_id}",
            "email": f"ml_{ml_user_id}{EMAIL_DOMAIN}",
            "password": secrets.token_hex(32),   # aléatoire : personne ne peut se connecter
            "salt": secrets.token_hex(16),
            "birthdate": BIRTHDATE,
            "is_verified": False,
        })
        playlist_ids = {title: uuid.uuid4() for title in DEFAULT_PLAYLISTS}
        playlists += [{"id": pid, "user_id": user_id, "title": title, "is_private": True}
                      for title, pid in playlist_ids.items()]
        # Une note MovieLens = un film vu : review + entrée dans l'Historique, comme dans l'app
        for movie_id, rating, rated_at in ratings:
            reviews.append({"user_id": user_id, "movie_id": movie_id, "rating": rating,
                            "has_spoiler_warning": False, "created_at": rated_at})
            history.append({"playlist_id": playlist_ids["Historique"], "movie_id": movie_id, "add_date": rated_at})

    with SessionLocal() as session:
        session.execute(insert(DBUser), users)
        session.execute(insert(DBPlaylist), playlists)
        session.execute(insert(t_playlist_media), history)
        session.execute(insert(t_review), reviews)
        session.commit()

    print(f"{len(users)} utilisateurs, {len(reviews)} reviews, "
          f"{len({m for r in ratings_by_user.values() for m, _, _ in r})} films notés")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--delete", action="store_true", help="supprime les utilisateurs MovieLens importés")
    args = parser.parse_args()
    # Garde-fou : ces faux utilisateurs n'ont rien à faire ailleurs qu'en local
    if os.getenv("DATABASE_HOST") not in ("localhost", "127.0.0.1"):
        sys.exit(f"Refusé : DATABASE_HOST={os.getenv('DATABASE_HOST')} n'est pas une base locale.")
    delete_imported() if args.delete else import_dataset()
