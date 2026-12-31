import random
import statistics
from datetime import date
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from typing import List

from domain.interfaces.repositories.i_playlist_repository import IPlaylistRepository
from domain.interfaces.repositories.i_recommendation_repository import IRecommendationRepository
from domain.interfaces.services.i_recommendation_service import IRecommendationService
from domain.models.movie_recommendation import MovieRecommendation
from domain.models.emotion import Emotion, EMOTION_GENRES, emotions_of
from domain.models.movie_review import MovieReview
from service.ml_state import get_ml
from service.nostalgia import (NOSTALGIA_EMOTION_WEIGHT, NOSTALGIA_MIN_SUCCESS, is_old, nostalgia_score,
                               success_scores)

SKIP_PENALTY = 0.5
FAVORITE_PREFERENCE = 1.0
WATCHLIST_PREFERENCE = 0.5
VARIETY_POOL = 40
VARIETY_SHARPNESS = 3


def _today() -> date:
    return date.today()
EMOTION_WEIGHT = 0.2
SECONDARY_EMOTION_PENALTY = 0.7
HOME_SEED_KEY = "home"
BECAUSE_SEED_KEY = "because"
LIKED_MIN_RATING = 7
LIKED_ANCHOR_POOL = 5
CREDIT_ROLES = {96: "actor", 537: "director", 1: "composer"}
CREDIT_WEIGHTS = {"actor": 1.0, "director": 2.0, "composer": 1.5}
SIMILARITY_WEIGHTS = {"keyword": 1.0, "actor": 2.0, "director": 4.0, "composer": 3.0, "genre": 0.5}
SIMILAR_POPULARITY_WEIGHT = 0.25
NOSTALGIA_AGE_RANGE = (5, 15)
NOSTALGIA_FADE_YEARS = 5


class RecommendationService(IRecommendationService):
    def __init__(self, repository: IRecommendationRepository, playlist_repository: IPlaylistRepository):
        self.repository = repository
        self.playlist_repository = playlist_repository
        self._nostalgia_success: dict = {}

    def _get_adaptive_weights(self, user_id: str, rating_count: int) -> tuple:
        ml = get_ml()
        if not ml or not ml.is_trained:
            return (0.0, 0.0, 1.0)
        user_known = user_id in ml.user_index
        if not user_known or rating_count < 5:
            return (0.05, 0.15, 0.80)
        elif rating_count < 20:
            return (0.30, 0.30, 0.40)
        else:
            return (0.30, 0.60, 0.10)

    def _normalize(self, medias: List[MovieRecommendation]) -> dict:
        if not medias:
            return {}
        weights = [m.weight for m in medias]
        max_w, min_w = max(weights), min(weights)
        if max_w == min_w:
            return {m.id: 1.0 for m in medias}
        return {m.id: (m.weight - min_w) / (max_w - min_w) for m in medias}

    def _jaccard_similarity(self, set1: set, set2: set) -> float:
        if not set1 or not set2:
            return 0.0
        intersection = len(set1 & set2)
        union = len(set1 | set2)
        return intersection / union if union > 0 else 0.0

    def _daily_pick(self, medias: List[MovieRecommendation], limit: int, user_id: str, emotion: Emotion | None) -> List[MovieRecommendation]:
        pool = medias[:max(VARIETY_POOL, limit * 3)]
        seed_key = emotion.value if emotion else HOME_SEED_KEY
        rng = random.Random(f"{user_id}:{seed_key}:{_today().isoformat()}")
        drawn = sorted(pool, key=lambda m: rng.random() ** (1 / max(m.weight, 1e-6) ** VARIETY_SHARPNESS), reverse=True)
        return drawn[:limit * 2]

    def _diversify(
        self,
        medias: List[MovieRecommendation],
        top_n: int = 10,
        diversity_penalty: float = 0.3
    ) -> List[MovieRecommendation]:
        if not medias:
            return []
        features = {m.id: set(m.keywords) | set(m.genres) for m in medias}
        selected = []
        candidates = list(medias)
        while len(selected) < top_n and candidates:
            best = None
            best_score = -1
            for candidate in candidates:
                score = candidate.weight
                if selected:
                    max_similarity = max(
                        self._jaccard_similarity(features[candidate.id], features[s.id])
                        for s in selected
                    )
                    score = score * (1 - diversity_penalty * max_similarity)
                if score > best_score:
                    best_score = score
                    best = candidate
            if best:
                selected.append(best)
                candidates.remove(best)
        return selected

    def _childhood_fit(self, release_year: int | None, birth_year: int | None) -> float | None:
        if release_year is None or birth_year is None:
            return None
        age = release_year - birth_year
        age_min, age_max = NOSTALGIA_AGE_RANGE
        if age_min <= age <= age_max:
            return 1.0
        distance = age_min - age if age < age_min else age - age_max
        return max(0.0, 1 - distance / NOSTALGIA_FADE_YEARS)

    def _emotion_score(self, media: MovieRecommendation, emotion: Emotion, birth_year: int | None) -> float:
        # Adéquation du film avec l'humeur, dans [0, 1].
        emotion_genres = EMOTION_GENRES[emotion]
        film_genres = set(media.genres)
        n_core = len(film_genres & set(emotion_genres.core))
        n_secondary = len(film_genres & set(emotion_genres.secondary))
        genre_fit = min(1.0, (n_core + 0.5 * n_secondary) / 2)
        if emotion == Emotion.NOSTALGIE:
            # Époque lointaine + gros succès ; l'enfance de l'utilisateur en bonus si on la connaît
            return nostalgia_score(self._nostalgia_success.get(media.id, 0.0), media.release_year,
                                   _today().year, self._childhood_fit(media.release_year, birth_year))
        return genre_fit

    def _is_main_emotion(self, media: MovieRecommendation, emotion: Emotion) -> bool:
        if emotion == Emotion.NOSTALGIE:
            return True
        genres = set(media.genres)
        film_emotions = [e for e in emotions_of(genres) if e != Emotion.NOSTALGIE]
        if emotion not in film_emotions or len(film_emotions) < 2:
            return True
        best = max(EMOTION_GENRES[e].affinity(genres) for e in film_emotions)
        return EMOTION_GENRES[emotion].affinity(genres) >= best

    def _with_emotion(self, taste: float, media: MovieRecommendation, emotion: Emotion | None, birth_year: int | None) -> float:
        if emotion is None:
            return taste
        weight = NOSTALGIA_EMOTION_WEIGHT if emotion == Emotion.NOSTALGIE else EMOTION_WEIGHT
        score = taste * (1 - weight) + self._emotion_score(media, emotion, birth_year) * weight
        if not self._is_main_emotion(media, emotion):
            score *= SECONDARY_EMOTION_PENALTY
        return score

    def _find_candidates(self, emotion: Emotion | None, include_adult: bool) -> List[MovieRecommendation]:
        movie_genres = self.repository.get_movie_genres()
        if emotion == Emotion.NOSTALGIE:
            return self._nostalgia_candidates(list(movie_genres), include_adult)
        if emotion is None:
            movie_ids = list(movie_genres)
        else:
            movie_ids = [movie_id for movie_id, genres in movie_genres.items() if emotion in emotions_of(genres)]
        return self.repository.find_candidates(movie_ids, include_adult)

    def _nostalgia_candidates(self, movie_ids: List[int], include_adult: bool) -> List[MovieRecommendation]:
        """Films sortis il y a 10 ans ou plus, dans la moitié haute des succès (popularité ou recette)."""
        year = _today().year
        old = [m for m in self.repository.find_candidates(movie_ids, include_adult) if is_old(m.release_year, year)]
        self._nostalgia_success = success_scores((m.id, m.popularity, m.revenue) for m in old)
        return [m for m in old if self._nostalgia_success[m.id] >= NOSTALGIA_MIN_SUCCESS]

    def _is_cold_start(self, user_id: str, watchlist_ids: list, history_ids: list, favorites_ids: list) -> bool:
        ml = get_ml()
        no_ml = not ml or user_id not in ml.user_index
        no_playlists = not watchlist_ids and not history_ids and not favorites_ids
        return no_ml and no_playlists

    def _get_cold_start_recommendations(self, emotion: Emotion | None, genre_medias: List[MovieRecommendation], user_id: str, limit: int = 10, seen_set: set | None = None, birth_year: int | None = None) -> List[MovieRecommendation]:
        if emotion is None:
            return []
        if seen_set:
            genre_medias = [m for m in genre_medias if m.id not in seen_set]
        for media in genre_medias:
            media.weight = media.popularity or 0
        popularity_scores = self._normalize(genre_medias)
        for media in genre_medias:
            media.weight = self._with_emotion(popularity_scores.get(media.id, 0.0), media, emotion, birth_year)
        genre_medias = sorted(genre_medias, key=lambda x: x.weight, reverse=True)
        return self._diversify(self._daily_pick(genre_medias, limit, user_id, emotion), top_n=limit, diversity_penalty=0.6)[:limit]

    def _get_seen_ids(self, user_id: str) -> set:
        seen = set(self.repository.get_swipe_movie_ids(user_id))
        for playlist in self.playlist_repository.get_playlists_by_user_id(user_id):
            if playlist.title in ("Watchlist", "Historique", "Favoris"):
                seen.update(m.movie_id for m in self.playlist_repository.get_playlist_medias(str(playlist.id)) or [])
        return seen

    def _similarity(self, anchor: MovieRecommendation, media: MovieRecommendation) -> float:
        def people(m: MovieRecommendation, job_id: int) -> set:
            return {c["person_id"] for c in m.credits if c["job_id"] == job_id}
        score = (
            len(set(anchor.keywords) & set(media.keywords)) * SIMILARITY_WEIGHTS["keyword"]
            + len(set(anchor.genres) & set(media.genres)) * SIMILARITY_WEIGHTS["genre"]
        )
        for job_id, role in CREDIT_ROLES.items():
            score += len(people(anchor, job_id) & people(media, job_id)) * SIMILARITY_WEIGHTS[role]
        return score

    def _content_scores(self, known: List[MovieRecommendation], preferences: dict,
                        candidates: List[MovieRecommendation]) -> dict:
        kw_weights: dict = defaultdict(float)
        person_weights = {role: defaultdict(float) for role in CREDIT_WEIGHTS}
        for media in known:
            w = preferences.get(media.id, 0)
            for kw in media.keywords:
                kw_weights[kw] += w
            for c in media.credits:
                role = CREDIT_ROLES.get(c["job_id"])
                if role:
                    person_weights[role][c["person_id"]] += w

        scores = {}
        for media in candidates:
            score = sum(kw_weights.get(kw, 0) for kw in media.keywords)
            for c in media.credits:
                role = CREDIT_ROLES.get(c["job_id"])
                if role:
                    score += person_weights[role].get(c["person_id"], 0) * CREDIT_WEIGHTS[role]
            scores[media.id] = score
        return scores

    def get_because_you_liked(self, user_id: str, limit: int = 20, include_adult: bool = False) -> dict:
        empty = {"anchor": None, "movies": []}
        liked_ids = self.repository.get_liked_movie_ids(user_id, LIKED_MIN_RATING, LIKED_ANCHOR_POOL, _today())
        if not liked_ids:
            return empty

        candidates = self._find_candidates(None, include_adult)
        by_id = {m.id: m for m in candidates}
        anchors = [by_id[i] for i in liked_ids if i in by_id]
        if not anchors:
            return empty

        rng = random.Random(f"{user_id}:{BECAUSE_SEED_KEY}:{_today().isoformat()}")
        anchor = rng.choice(anchors)

        seen = self._get_seen_ids(user_id) | set(liked_ids) | {anchor.id}
        scored = []
        for media in candidates:
            if media.id in seen:
                continue
            score = self._similarity(anchor, media)
            if score > SIMILARITY_WEIGHTS["genre"] * len(anchor.genres):
                media.weight = score
                scored.append(media)

        if scored:
            max_score = max(m.weight for m in scored)
            max_popularity = max(m.popularity or 0 for m in scored) or 1
            for media in scored:
                media.weight = ((1 - SIMILAR_POPULARITY_WEIGHT) * media.weight / max_score
                                + SIMILAR_POPULARITY_WEIGHT * (media.popularity or 0) / max_popularity)
        scored.sort(key=lambda m: m.weight, reverse=True)
        return {"anchor": {"id": anchor.id, "title": anchor.title}, "movies": scored[:limit]}

    def get_recommendations(
        self,
        emotion: Emotion | None,
        user_id: str,
        limit: int = 10,
        exclude_ids: list[int] | None = None,
        include_adult: bool = False
    ):
        if limit < 1:
            limit = 1
        if limit > 50:
            limit = 50

        # Phase 1 : toutes les requêtes indépendantes en parallèle
        with ThreadPoolExecutor() as ex:
            f_skip      = ex.submit(self.repository.get_skip_movie_ids, user_id)
            f_playlists = ex.submit(self.playlist_repository.get_playlists_by_user_id, user_id)
            f_swipes    = ex.submit(self.repository.get_swipe_movie_ids, user_id)
            f_genres    = ex.submit(self._find_candidates, emotion, include_adult)
            f_birth     = ex.submit(self.repository.get_user_birth_year, user_id)

        skip_ids       = f_skip.result()
        user_playlists = f_playlists.result()
        swipe_ids      = f_swipes.result()
        emotion_pool   = f_genres.result()
        genre_medias   = emotion_pool
        birth_year     = f_birth.result()
        if birth_year is not None and date.today().year - birth_year < NOSTALGIA_AGE_RANGE[1]:
            birth_year = None

        skip_set = set(skip_ids)
        exclude_set = set(exclude_ids or [])

        user_watchlist_id = user_history_id = user_favorites_id = ""
        for item in user_playlists:
            if item.title == "Watchlist":
                user_watchlist_id = str(item.id)
            if item.title == "Historique":
                user_history_id = str(item.id)
            if item.title == "Favoris":
                user_favorites_id = str(item.id)

        # Phase 2 : contenu des playlists en parallèle
        with ThreadPoolExecutor() as ex:
            f_watchlist  = ex.submit(self.playlist_repository.get_playlist_medias, user_watchlist_id)
            f_history    = ex.submit(self.playlist_repository.get_playlist_medias, user_history_id)
            f_favorites  = ex.submit(self.playlist_repository.get_playlist_medias, user_favorites_id)

        user_watchlist = f_watchlist.result() or []
        user_history   = f_history.result()   or []
        user_favorites = f_favorites.result() or []

        # Playlists can also hold series (movie_id is None): recommendations only use movies
        watchlist_ids       = [m.movie_id for m in user_watchlist if m.movie_id is not None]
        playlist_history_ids = [m.movie_id for m in user_history if m.movie_id is not None]
        history_ids         = list(dict.fromkeys(playlist_history_ids + swipe_ids))
        favorites_ids       = [m.movie_id for m in user_favorites if m.movie_id is not None]

        if self._is_cold_start(user_id, watchlist_ids, history_ids, favorites_ids):
            print(f"Cold start détecté pour user {user_id}")
            return self._get_cold_start_recommendations(emotion, emotion_pool, user_id, limit=limit, birth_year=birth_year)

        # Phase 3 : données de contenu en parallèle
        known_ids = list(dict.fromkeys(watchlist_ids + history_ids + favorites_ids))
        with ThreadPoolExecutor() as ex:
            f_known   = ex.submit(self.repository.find_by_ids_recommendation, known_ids)
            f_reviews = ex.submit(self.repository.find_with_review, user_id, history_ids) if history_ids else None

        history_reviews: List[MovieReview] = f_reviews.result() if f_reviews else []
        rating_count = len(history_reviews)
        review_map = defaultdict(list)
        for r in history_reviews:
            review_map[r.movie_id].append(r.rating)

        # Une préférence par film, dans [-1, 1] : le favori l'emporte sur la note, la note sur la watchlist
        preferences: dict = {movie_id: WATCHLIST_PREFERENCE for movie_id in watchlist_ids}
        preferences.update({movie_id: (statistics.fmean(ratings) - 5) / 5 for movie_id, ratings in review_map.items()})
        preferences.update({movie_id: FAVORITE_PREFERENCE for movie_id in favorites_ids})

        seen_set = set(history_ids) | set(favorites_ids) | set(watchlist_ids) | exclude_set
        if seen_set:
            genre_medias = [m for m in genre_medias if m.id not in seen_set]

        candidate_ids = [m.id for m in genre_medias]

        if not genre_medias:
            return self._get_cold_start_recommendations(emotion, emotion_pool, user_id, limit=limit, seen_set=seen_set, birth_year=birth_year)

        scores = self._content_scores(f_known.result(), preferences, genre_medias)
        for media in genre_medias:
            media.weight = scores[media.id]

        w_svd, w_als, w_content = self._get_adaptive_weights(user_id, rating_count)

        content_scores = self._normalize(genre_medias)
        svd_scores = {}
        als_scores = {}

        ml = get_ml()
        if ml and ml.is_trained:
            svd_scores = ml.predict_svd_batch(user_id, candidate_ids)
            als_scores = ml.predict_als(user_id, candidate_ids)

        for media in genre_medias:
            taste_score = (
                svd_scores.get(media.id, 0.0) * w_svd
                + als_scores.get(media.id, 0.0) * w_als
                + content_scores.get(media.id, 0.0) * w_content
            )
            media.weight = self._with_emotion(taste_score, media, emotion, birth_year)
            if media.id in skip_set:
                media.weight *= SKIP_PENALTY

        genre_medias = sorted(genre_medias, key=lambda x: x.popularity, reverse=True)
        genre_medias = sorted(genre_medias, key=lambda x: x.weight, reverse=True)

        diversified = self._diversify(self._daily_pick(genre_medias, limit, user_id, emotion), top_n=limit, diversity_penalty=0.5)
        return diversified[:limit]