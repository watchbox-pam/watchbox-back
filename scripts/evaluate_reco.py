"""Mesure hors ligne de la qualité des recommandations.

Principe (validation croisée en 5 plis) : pour chaque utilisateur mesuré, on cache 1/5 de ses
films aimés, on calcule ses recos sans eux, et on compte combien de films cachés ressortent dans
le top K. On recommence 5 fois pour que chaque film aimé soit caché une fois.

Les films cachés sont retirés de tout ce que la reco lit : playlists, swipes, notes, et données
d'entraînement du ML (un modèle est réentraîné en mémoire à chaque pli, rien n'est sauvegardé).
Le script ne fait que des lectures en base.

Score : rappel@K = films cachés retrouvés dans le top K / films cachés qu'on pouvait retrouver
(ceux qui font partie du pool de l'émotion demandée). Comparé à deux bases : "les plus populaires"
et "au hasard". Une reco utile doit battre les deux.

Les utilisateurs mesurés viennent surtout de MovieLens (python -m scripts.import_movielens) :
sans lui, la base locale n'a qu'un utilisateur mesurable, dont les films aimés viennent presque
tous du swipe (films très populaires uniquement), ce qui fausse la comparaison.

Usage (depuis la racine de watchbox-back) :
    python -m scripts.evaluate_reco               # 60 utilisateurs tirés au hasard (~7 min)
    python -m scripts.evaluate_reco --users 200   # plus précis, plus long
"""
import argparse
import copy
import datetime
import random
import time
import uuid
from collections import defaultdict
from typing import Dict, List, Set
from unittest.mock import patch

from sqlalchemy import func, select

from database.db import SessionLocal
from database.models import t_review
from domain.models.emotion import Emotion
from repository.playlist_repository import PlaylistRepository
from repository.recommentation_repository import RecommendationRepository
from service.ml_service import MLService
from service.recommendation_service import RecommendationService

LIKED_RATING = 8          # note /10 à partir de laquelle un film est considéré comme aimé (4/5 MovieLens)
MIN_LIKED_MOVIES = 20     # en dessous, l'utilisateur n'a pas assez de films aimés pour être mesuré
FOLDS = 5
TOP_K = (10, 20)
SEED = 42                 # même tirage et même découpage à chaque lancement : scores comparables
EVALUATION_DAY = datetime.date(2026, 1, 1)  # la variété quotidienne de la reco dépend du jour : on le fige


class HiddenRecommendationRepository(RecommendationRepository):
    """Le repository de reco, avec les films cachés retirés des données de chaque utilisateur."""

    def __init__(self, hidden: Dict[str, Set[int]]):
        self.hidden = hidden
        self._known_movies = {}

    def _hidden_for(self, user_id) -> Set[int]:
        return self.hidden.get(str(user_id), set())

    def find_by_ids_recommendation(self, ids):
        # Même requête pour les 8 émotions et les 2 tailles de top d'un utilisateur : mise en cache
        key = tuple(sorted(ids))
        if key not in self._known_movies:
            self._known_movies[key] = super().find_by_ids_recommendation(ids)
        return self._known_movies[key]

    def get_skip_movie_ids(self, user_id):
        return [m for m in super().get_skip_movie_ids(user_id) if m not in self._hidden_for(user_id)]

    def get_swipe_movie_ids(self, user_id):
        return [m for m in super().get_swipe_movie_ids(user_id) if m not in self._hidden_for(user_id)]

    def find_with_review(self, user_id, movie_ids):
        return [r for r in super().find_with_review(user_id, movie_ids) if r.movie_id not in self._hidden_for(user_id)]

    def get_all_reviews(self):
        return [r for r in super().get_all_reviews() if r["movie_id"] not in self._hidden_for(r["user_id"])]

    def get_all_implicit_feedback(self):
        return [r for r in super().get_all_implicit_feedback() if r["movie_id"] not in self._hidden_for(r["user_id"])]


class HiddenPlaylistRepository(PlaylistRepository):
    def __init__(self, hidden: Dict[str, Set[int]], owner_of_playlist: Dict[str, str]):
        self.hidden, self.owner_of_playlist = hidden, owner_of_playlist

    def get_playlist_medias(self, playlist_id):
        hidden = self.hidden.get(self.owner_of_playlist.get(str(playlist_id)), set())
        return [m for m in super().get_playlist_medias(playlist_id) or [] if m.movie_id not in hidden]


def find_users_to_measure() -> Dict[str, List[int]]:
    with SessionLocal() as session:
        rows = session.execute(
            select(t_review.c.user_id, func.array_agg(func.distinct(t_review.c.movie_id)))
            .where(t_review.c.rating >= LIKED_RATING, t_review.c.movie_id != None)  # noqa: E711
            .group_by(t_review.c.user_id)
        ).all()
    return {str(user_id): sorted(movies) for user_id, movies in rows if len(movies) >= MIN_LIKED_MOVIES}


def seen_movies(service: RecommendationService, user_id: str) -> Set[int]:
    # Ce que la reco exclut d'office : contenu des playlists + films swipés like/dislike
    seen = set(service.repository.get_swipe_movie_ids(user_id))
    for playlist in service.playlist_repository.get_playlists_by_user_id(user_id):
        seen |= {m.movie_id for m in service.playlist_repository.get_playlist_medias(str(playlist.id))}
    return seen


def evaluate(max_users: int) -> None:
    started = time.time()
    rng = random.Random(SEED)
    all_users = find_users_to_measure()
    if not all_users:
        print(f"Aucun utilisateur avec au moins {MIN_LIKED_MOVIES} films aimés (note >= {LIKED_RATING}).")
        print("Importe MovieLens d'abord : python -m scripts.import_movielens")
        return
    users = {u: all_users[u] for u in rng.sample(sorted(all_users), min(max_users, len(all_users)))}
    print(f"{len(users)} utilisateurs mesurés (sur {len(all_users)} mesurables), "
          f"{sum(map(len, users.values()))} films aimés\n")

    repository = RecommendationRepository()
    # Le pool de chaque émotion ne dépend pas de l'utilisateur : chargé une seule fois.
    # Copie à chaque appel, car la reco modifie le poids (weight) des films.
    pools = {e: RecommendationService(repository, None)._find_emotion_candidates(e, include_adult=False) for e in Emotion}
    cached_pool = lambda _service, emotion, _adult: [copy.copy(m) for m in pools[emotion]]

    playlists = PlaylistRepository()
    owner_of_playlist = {str(p.id): u for u in users for p in playlists.get_playlists_by_user_id(u)}

    folds = {u: [set(liked[f::FOLDS]) for f in range(FOLDS)]
             for u, liked in ((u, rng.sample(liked, len(liked))) for u, liked in users.items())}
    hits = {name: defaultdict(int) for name in ("reco", "populaires", "hasard")}
    targets = 0

    for fold in range(FOLDS):
        hidden = {u: folds[u][fold] for u in users}
        reco_repo = HiddenRecommendationRepository(hidden)
        service = RecommendationService(reco_repo, HiddenPlaylistRepository(hidden, owner_of_playlist))
        ml = MLService()
        ml.train(reco_repo.get_all_reviews(), reco_repo.get_all_implicit_feedback())

        with patch("service.recommendation_service.get_ml", return_value=ml), \
             patch("service.recommendation_service._today", return_value=EVALUATION_DAY), \
             patch.object(RecommendationService, "_find_emotion_candidates", cached_pool):
            for user_id in users:
                seen = seen_movies(service, user_id)
                for emotion in Emotion:
                    pool = [m for m in pools[emotion] if m.id not in seen]
                    to_find = hidden[user_id] & {m.id for m in pool}
                    if not to_find:
                        continue
                    targets += len(to_find)
                    populars = [m.id for m in sorted(pool, key=lambda m: m.popularity or 0, reverse=True)]
                    randoms = [m.id for m in rng.sample(pool, len(pool))]
                    for k in TOP_K:
                        # UUID comme check_jwt_token : le modèle ML indexe les utilisateurs par UUID
                        recos = [m.id for m in service.get_recommendations(emotion, uuid.UUID(user_id), limit=k)]
                        hits["reco"][k] += len(to_find & set(recos))
                        hits["populaires"][k] += len(to_find & set(populars[:k]))
                        hits["hasard"][k] += len(to_find & set(randoms[:k]))
        print(f"pli {fold + 1}/{FOLDS} terminé ({time.time() - started:.0f} s)")

    print(f"\n{targets} films cachés à retrouver ({FOLDS} plis x {len(Emotion)} émotions)")
    print(f"{'':12}" + "".join(f"rappel@{k:<6}" for k in TOP_K))
    for name, by_k in hits.items():
        print(f"{name:12}" + "".join(f"{100 * by_k[k] / targets:>6.1f} %   " for k in TOP_K))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--users", type=int, default=60, help="nombre d'utilisateurs mesurés (défaut : 60)")
    evaluate(parser.parse_args().users)
