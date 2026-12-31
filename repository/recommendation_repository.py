import copy
import logging
import threading
import time
from datetime import date
from typing import Dict, List, Optional, Set, Tuple

from sqlalchemy import Float, Integer, and_, case, cast, distinct, extract, func, literal, or_, select, union_all
from sqlalchemy.dialects.postgresql import array

from database.db import SessionLocal
from database.models import (
    Credit as DBCredit,
    MediaKeyword as DBMediaKeyword,
    Movie as DBMovie,
    Playlist as DBPlaylist,
    PlaylistMedia as DBPlaylistMedia,
    Review as DBReview,
    Swipe as DBSwipe,
    User as DBUser,
    t_movie_movie_genre,
)
from domain.interfaces.repositories.i_recommendation_repository import IRecommendationRepository
from domain.models.movie_recommendation import MovieRecommendation
from domain.models.movie_review import MovieReview

logger = logging.getLogger(__name__)

# Catalogue des films candidats (genres, mots-clés, casting) gardé en mémoire : le relire à chaque
# demande prenait plusieurs secondes avec ~17 000 films. Passé ce délai, l'ancien catalogue reste
# servi pendant qu'il est rechargé en arrière-plan.
CATALOGUE_TTL_SECONDS = 600


class _CatalogueCache:
    def __init__(self):
        self.lock = threading.Lock()
        self.loaded_at = 0.0
        self.movies: Optional[Dict[int, MovieRecommendation]] = None
        self.adult_ids: Set[int] = set()
        self.refreshing = False


_cache = _CatalogueCache()

ACTOR_CREDIT_TYPE = 1
CREW_CREDIT_TYPE = 2
DIRECTOR_JOB_ID = 537
COMPOSER_JOB_ID = 1
MUSIC_JOB_ID = 17
TOP_BILLED_ORDER = 10

# Acteurs principaux (order < 10) + réalisateurs + compositeurs : les seuls crédits utilisés par le scoring.
_SCORED_CREDITS = or_(
    and_(DBCredit.type == ACTOR_CREDIT_TYPE, DBCredit.order < TOP_BILLED_ORDER),
    and_(DBCredit.type == CREW_CREDIT_TYPE, DBCredit.job_id.in_([DIRECTOR_JOB_ID, COMPOSER_JOB_ID, MUSIC_JOB_ID])),
)
# Mots-clés et crédits sont en LEFT JOIN : un film sans mot-clé (ou sans crédit utilisable)
# reste candidat et est noté sur ses autres signaux. Le FILTER écarte la ligne NULL du LEFT JOIN :
# array_agg renvoie alors NULL, converti en liste vide côté Python.
_KEYWORD_IDS = func.array_agg(distinct(DBMediaKeyword.keyword_id)).filter(DBMediaKeyword.keyword_id != None)  # noqa: E711
# array_agg de paires [person_id, job_id] dédoublonnées → tableau 2D d'entiers
_CREDIT_PAIRS = func.array_agg(distinct(array([DBCredit.person_id, DBCredit.job_id]))).filter(DBCredit.person_id != None)  # noqa: E711


def _with_scoring_data(query):
    # Le filtre des crédits va dans le ON et pas dans le WHERE : dans le WHERE,
    # il éliminerait les lignes NULL et le LEFT JOIN redeviendrait un INNER JOIN.
    return (
        query
        .join(t_movie_movie_genre, t_movie_movie_genre.c.movie_id == DBMovie.id)
        .outerjoin(DBMediaKeyword, DBMediaKeyword.movie_id == DBMovie.id)
        .outerjoin(DBCredit, and_(DBCredit.movie_id == DBMovie.id, _SCORED_CREDITS))
    )


def _to_credits(pairs) -> List[dict]:
    credits = [{"person_id": int(person_id), "job_id": int(job_id) if job_id is not None else None}
               for person_id, job_id in pairs or []]
    has_composer = any(c["job_id"] == COMPOSER_JOB_ID for c in credits)
    return [
        {**c, "job_id": COMPOSER_JOB_ID} if c["job_id"] == MUSIC_JOB_ID else c
        for c in credits
        if not (has_composer and c["job_id"] == MUSIC_JOB_ID)
    ]



class RecommendationRepository(IRecommendationRepository):
    def find_by_ids_recommendation(self, ids: List[int]):
        medias = []
        with SessionLocal() as session:
            results = session.execute(
                _with_scoring_data(select(
                    DBMovie.id,
                    func.array_agg(distinct(t_movie_movie_genre.c.genre_id)),
                    _KEYWORD_IDS,
                    _CREDIT_PAIRS,
                ))
                .where(DBMovie.id.in_(ids))
                .group_by(DBMovie.id)
            ).all()
            for movie_id, genres, keywords, credits in results:
                medias.append(MovieRecommendation(
                    id=movie_id,
                    genres=genres,
                    keywords=keywords or [],
                    credits=_to_credits(credits),
                    poster_path="",
                    popularity=0,
                    title="",
                    weight=0
                ))
        return medias

    def find_candidates(self, movie_ids: List[int], include_adult: bool = False) -> List[MovieRecommendation]:
        movies, adult_ids = self._catalogue()
        # Copies : les services écrivent leur score dans `weight`
        return [
            copy.copy(movies[movie_id]) for movie_id in movie_ids
            if movie_id in movies and (include_adult or movie_id not in adult_ids)
        ]

    def get_movie_genres(self) -> Dict[int, Set[int]]:
        movies, _ = self._catalogue()
        return {movie_id: set(movie.genres or []) for movie_id, movie in movies.items()}

    def warm_catalogue(self) -> None:
        """Chargement au démarrage du back, pour que le premier utilisateur n'attende pas."""
        self._catalogue()

    # ------------------------------------------------------------ cache du catalogue
    def _catalogue(self) -> Tuple[Dict[int, MovieRecommendation], Set[int]]:
        if _cache.movies is not None:
            if time.monotonic() - _cache.loaded_at >= CATALOGUE_TTL_SECONDS:
                self._refresh_in_background()
            return _cache.movies, _cache.adult_ids
        with _cache.lock:   # premier chargement : une seule requête, les autres attendent
            if _cache.movies is None:
                self._reload()
        return _cache.movies, _cache.adult_ids

    def _refresh_in_background(self) -> None:
        with _cache.lock:
            if _cache.refreshing:
                return
            _cache.refreshing = True

        def run():
            try:
                self._reload()
            except Exception:
                logger.exception("Rechargement du catalogue échoué, l'ancien est conservé")
            finally:
                _cache.refreshing = False

        threading.Thread(target=run, daemon=True).start()

    def _reload(self) -> None:
        started = time.monotonic()
        movies, adult_ids = self._load_catalogue()
        _cache.movies, _cache.adult_ids, _cache.loaded_at = movies, adult_ids, time.monotonic()
        logger.warning("Catalogue de recommandation chargé : %d films en %.1f s",
                       len(movies), time.monotonic() - started)

    def _load_catalogue(self) -> Tuple[Dict[int, MovieRecommendation], Set[int]]:
        """Quatre requêtes simples (films, genres, mots-clés, casting) assemblées en Python.

        Une seule requête avec les jointures croisait, pour chaque film, tous ses mots-clés avec
        tout son casting (20 × 12 = 240 lignes par film avant dédoublonnage) : beaucoup plus lente.
        """
        with SessionLocal() as session:
            genres = dict(session.execute(
                select(t_movie_movie_genre.c.movie_id, func.array_agg(distinct(t_movie_movie_genre.c.genre_id)))
                .group_by(t_movie_movie_genre.c.movie_id)
            ).all())
            keywords = dict(session.execute(
                select(DBMediaKeyword.movie_id, func.array_agg(distinct(DBMediaKeyword.keyword_id)))
                .where(DBMediaKeyword.movie_id.is_not(None))
                .group_by(DBMediaKeyword.movie_id)
            ).all())
            credits = dict(session.execute(
                select(DBCredit.movie_id, func.array_agg(distinct(array([DBCredit.person_id, DBCredit.job_id]))))
                .where(DBCredit.movie_id.is_not(None), _SCORED_CREDITS)
                .group_by(DBCredit.movie_id)
            ).all())
            rows = session.execute(
                select(
                    DBMovie.id,
                    DBMovie.popularity,
                    DBMovie.title,
                    DBMovie.poster_path,
                    cast(extract("year", DBMovie.release_date), Integer),
                    DBMovie.adult,
                    DBMovie.revenue,
                )
            ).all()

        movies: Dict[int, MovieRecommendation] = {}
        adult_ids: Set[int] = set()
        for movie_id, popularity, title, poster_path, release_year, adult, revenue in rows:
            if movie_id not in genres:   # comme avant : un film sans genre n'est pas candidat
                continue
            movies[movie_id] = MovieRecommendation(
                id=movie_id,
                popularity=popularity,
                title=title,
                poster_path=poster_path,
                genres=list(genres[movie_id]),
                keywords=list(keywords.get(movie_id) or []),
                credits=_to_credits(credits.get(movie_id)),
                weight=0,
                release_year=release_year,
                revenue=revenue
            )
            if adult:
                adult_ids.add(movie_id)
        return movies, adult_ids

    def find_with_review(self, user_id: str, movie_ids: List[int]) -> List[MovieReview]:
        medias: List[MovieReview] = []
        with SessionLocal() as session:
            results = session.execute(
                select(DBReview.movie_id, DBReview.rating)
                .where(
                    DBReview.user_id == user_id,
                    DBReview.movie_id.in_(movie_ids),
                    DBReview.rating != None,  # noqa: E711 — les commentaires n'ont pas de note
                )
            ).all()
            for movie_id, rating in results:
                medias.append(MovieReview(
                    user_id=user_id,
                    movie_id=movie_id,
                    rating=rating
                ))
        return medias

    def get_all_reviews(self) -> List[dict]:
        with SessionLocal() as session:
            results = session.execute(
                select(DBReview.user_id, DBReview.movie_id, DBReview.rating)
                # Notes de films uniquement (les séries ont movie_id NULL)
                .where(DBReview.rating != None, DBReview.movie_id != None)  # noqa: E711
            ).all()
            return [{"user_id": user_id, "movie_id": movie_id, "rating": rating} for user_id, movie_id, rating in results]

    def get_swipe_movie_ids(self, user_id: str) -> List[int]:
        with SessionLocal() as session:
            return list(session.execute(
                select(DBSwipe.movie_id).where(
                    DBSwipe.user_id == user_id,
                    DBSwipe.direction.in_(["like", "dislike"]),
                    DBSwipe.movie_id != None,  # noqa: E711
                )
            ).scalars())

    def get_all_implicit_feedback(self) -> List[dict]:
        # Alimente l'ALS uniquement. Deux pièges à conserver :
        # - playlist_media n'a pas de user_id → on prend p.user_id (propriétaire de la playlist)
        # - les poids sont castés en float, sinon psycopg renvoie des Decimal et _train_als plante
        with SessionLocal() as session:
            playlist_feedback = (
                select(
                    DBPlaylist.user_id,
                    DBPlaylistMedia.movie_id,
                    cast(case((DBPlaylist.title == "Favoris", literal(2.0)), else_=literal(1.0)), Float).label("weight"),
                )
                .select_from(DBPlaylistMedia)
                .join(DBPlaylist, DBPlaylist.id == DBPlaylistMedia.playlist_id)
                .where(
                    DBPlaylist.title.in_(["Watchlist", "Favoris"]),
                    # These playlists can also hold series: the model only learns from movies
                    DBPlaylistMedia.movie_id.is_not(None),
                )
            )
            swipe_feedback = (
                select(
                    DBSwipe.user_id,
                    DBSwipe.movie_id,
                    cast(case((DBSwipe.direction == "like", literal(1.5)), else_=literal(-0.5)), Float).label("weight"),
                )
                .where(DBSwipe.direction.in_(["like", "dislike"]), DBSwipe.movie_id != None)  # noqa: E711
            )
            results = session.execute(union_all(playlist_feedback, swipe_feedback)).all()
            return [{"user_id": user_id, "movie_id": movie_id, "weight": weight} for user_id, movie_id, weight in results]

    def get_skip_movie_ids(self, user_id: str) -> List[int]:
        with SessionLocal() as session:
            return list(session.execute(
                select(DBSwipe.movie_id).where(
                    DBSwipe.user_id == user_id,
                    DBSwipe.direction == "skip",
                    DBSwipe.movie_id != None,  # noqa: E711
                )
            ).scalars())

    def get_liked_movie_ids(self, user_id: str, min_rating: int, limit: int, before: date) -> List[int]:
        with SessionLocal() as session:
            return list(session.execute(
                select(DBReview.movie_id)
                .where(
                    DBReview.user_id == user_id,
                    DBReview.movie_id.is_not(None),
                    DBReview.rating >= min_rating,
                    or_(DBReview.created_at.is_(None), DBReview.created_at < before),
                )
                .order_by(DBReview.created_at.desc().nulls_last(), DBReview.id.desc())
                .limit(limit)
            ).scalars())

    def get_user_birth_year(self, user_id: str) -> int | None:
        with SessionLocal() as session:
            return session.execute(
                select(cast(extract("year", DBUser.birthdate), Integer)).where(DBUser.id == user_id)
            ).scalar_one_or_none()