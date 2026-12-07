import numpy as np
import pickle
from collections import defaultdict
from typing import Dict, List
from scipy.sparse import csr_matrix
from scipy.sparse.linalg import svds

ALS_ALPHA = 5


class MLService:
    def __init__(self):
        self.user_index: Dict[str, int] = {}
        self.movie_index: Dict[int, int] = {}
        self.movie_ids: List[int] = []
        self.user_factors_svd: np.ndarray = None
        self.item_factors_svd: np.ndarray = None
        self.user_factors_als: np.ndarray = None
        self.item_factors_als: np.ndarray = None
        self.is_trained = False

    def train(self, ratings: List[dict], implicit_feedback: List[dict]):
        if not ratings and not implicit_feedback:
            return
        self._build_indexes(ratings, implicit_feedback)
        if ratings:
            self._train_svd(ratings)
        self._train_als(implicit_feedback, ratings)
        self.is_trained = True

    def _build_indexes(self, ratings: List[dict], implicit_feedback: List[dict]):
        for r in ratings + implicit_feedback:
            if r["user_id"] not in self.user_index:
                self.user_index[r["user_id"]] = len(self.user_index)
            movie_id = r.get("movie_id")
            if movie_id and movie_id not in self.movie_index:
                self.movie_index[movie_id] = len(self.movie_index)
                self.movie_ids.append(movie_id)

    def _train_svd(self, ratings: List[dict]):
        n_users = len(self.user_index)
        n_movies = len(self.movie_index)
        if n_users < 2 or n_movies < 2:
            return

        matrix = np.zeros((n_users, n_movies))
        for r in ratings:
            uid = self.user_index.get(r["user_id"])
            mid = self.movie_index.get(r["movie_id"])
            if uid is not None and mid is not None:
                matrix[uid][mid] = r["rating"]

        k = min(50, n_users - 1, n_movies - 1)
        sparse_matrix = csr_matrix(matrix)
        U, sigma, Vt = svds(sparse_matrix, k=k)

        self.user_factors_svd = U * sigma
        self.item_factors_svd = Vt.T

    def _train_als(self, implicit_feedback: List[dict], ratings: List[dict], factors: int = 20,
                   iterations: int = 10, regularization: float = 0.1, alpha: float = ALS_ALPHA):
        # ALS implicite (Hu, Koren, Volinsky 2008) : préférence 1 si le signal est positif, 0 sinon ;
        # confiance 1 + alpha * |signal|. Les films sans interaction comptent comme 0 avec confiance 1.
        n_users = len(self.user_index)
        n_movies = len(self.movie_index)
        if n_users < 2 or n_movies < 2:
            return

        signals: Dict[tuple, float] = defaultdict(float)
        for fb in implicit_feedback:
            signals[(fb["user_id"], fb["movie_id"])] += fb["weight"]
        for r in ratings:
            signals[(r["user_id"], r["movie_id"])] += (r["rating"] - 5) / 5

        rows, cols, values = [], [], []
        for (user_id, movie_id), value in signals.items():
            uid, mid = self.user_index.get(user_id), self.movie_index.get(movie_id)
            if uid is not None and mid is not None and value != 0:
                rows.append(uid)
                cols.append(mid)
                values.append(value)
        if not values:
            return

        values = np.array(values)
        confidence = csr_matrix((1 + alpha * np.abs(values), (rows, cols)), shape=(n_users, n_movies))
        preference = csr_matrix(((values > 0).astype(float), (rows, cols)), shape=(n_users, n_movies))

        k = min(factors, n_users - 1, n_movies - 1)
        rng = np.random.default_rng(42)
        X = rng.normal(0, 0.1, (n_users, k))
        Y = rng.normal(0, 0.1, (n_movies, k))
        for _ in range(iterations):
            X = self._als_step(Y, confidence, preference, regularization)
            Y = self._als_step(X, confidence.T.tocsr(), preference.T.tocsr(), regularization)

        self.user_factors_als = X
        self.item_factors_als = Y

    @staticmethod
    def _als_step(fixed: np.ndarray, confidence: csr_matrix, preference: csr_matrix, regularization: float) -> np.ndarray:
        k = fixed.shape[1]
        base = fixed.T @ fixed + regularization * np.eye(k)
        solved = np.zeros((confidence.shape[0], k))
        for row in range(confidence.shape[0]):
            start, end = confidence.indptr[row], confidence.indptr[row + 1]
            if start == end:
                continue
            idx = confidence.indices[start:end]
            c = confidence.data[start:end]
            p = preference.data[start:end]
            f = fixed[idx]
            solved[row] = np.linalg.solve(base + (f.T * (c - 1)) @ f, (f.T * c) @ p)
        return solved

    def predict_svd(self, user_id: str, movie_id: int) -> float:
        return self.predict_svd_batch(user_id, [movie_id]).get(movie_id, 0.0)

    def predict_svd_batch(self, user_id: str, movie_ids: List[int]) -> Dict[int, float]:
        result = {mid: 0.0 for mid in movie_ids}
        if self.user_factors_svd is None or self.item_factors_svd is None:
            return result
        uid = self.user_index.get(user_id)
        if uid is None:
            return result
        ids_arr = np.array(movie_ids)
        indices = np.array([self.movie_index.get(mid, -1) for mid in movie_ids])
        valid = indices >= 0
        if valid.any():
            scores = self.item_factors_svd[indices[valid]] @ self.user_factors_svd[uid]
            scores = np.clip(scores / 10.0, 0.0, 1.0)
            for mid, score in zip(ids_arr[valid].tolist(), scores.tolist()):
                result[mid] = score
        return result

    def predict_als(self, user_id: str, movie_ids: List[int]) -> Dict[int, float]:
        result = {mid: 0.0 for mid in movie_ids}
        if self.user_factors_als is None or self.item_factors_als is None:
            return result
        uid = self.user_index.get(user_id)
        if uid is None:
            return result
        ids_arr = np.array(movie_ids)
        indices = np.array([self.movie_index.get(mid, -1) for mid in movie_ids])
        valid = indices >= 0
        if valid.any():
            scores = self.item_factors_als[indices[valid]] @ self.user_factors_als[uid]
            scores = np.clip(scores, 0.0, 1.0)
            for mid, score in zip(ids_arr[valid].tolist(), scores.tolist()):
                result[mid] = score
        return result

    def save(self, path: str = "ml_model.pkl"):
        with open(path, "wb") as f:
            pickle.dump(self, f)

    @staticmethod
    def load(path: str = "ml_model.pkl") -> "MLService":
        with open(path, "rb") as f:
            return pickle.load(f)