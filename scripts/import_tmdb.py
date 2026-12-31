"""Importe en masse les films et séries les plus populaires de TMDB dans la base.

    python scripts/import_tmdb.py --type movie --limit 20000
    python scripts/import_tmdb.py --type tv --limit 8000
    python scripts/import_tmdb.py --type all --limit 200 --dry-run     # essai sans rien écrire

Par défaut :
- les titres déjà complets en base sont mis à jour (fiche, popularité, plateformes) sans toucher
  à leurs crédits ni à leurs mots-clés ; --refresh-people les remplace aussi ;
- --only-new ignore complètement les titres déjà en base (le plus rapide pour reprendre un import).
Variables d'environnement : TMDB_BASE_URL, TMDB_API_KEY (comme le back) et la connexion à la base.
"""
import argparse
import logging
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Optional

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dotenv import load_dotenv  # noqa: E402

load_dotenv()

from repository.tmdb_import_repository import TmdbImportRepository  # noqa: E402
from service.tmdb_import import (  # noqa: E402
    MOVIE_APPEND, TV_APPEND, export_urls, is_usable, movie_rows, parse_export, select_ids, tv_rows,
)

log = logging.getLogger("import_tmdb")


class RateLimiter:
    """Au plus `rate` requêtes par seconde, tous threads confondus."""

    def __init__(self, rate: float):
        self.interval = 1.0 / rate
        self.lock = threading.Lock()
        self.next_at = time.monotonic()

    def wait(self) -> None:
        with self.lock:
            now = time.monotonic()
            delay = self.next_at - now
            self.next_at = max(now, self.next_at) + self.interval
        if delay > 0:
            time.sleep(delay)


class Tmdb:
    def __init__(self, rate: float):
        self.base_url = (os.getenv("TMDB_BASE_URL") or "https://api.themoviedb.org/3").rstrip("/")
        api_key = os.getenv("TMDB_API_KEY")
        if not api_key:
            sys.exit("TMDB_API_KEY manquant (fichier .env du back)")
        self.headers = {"accept": "application/json", "Authorization": f"Bearer {api_key}"}
        self.limiter = RateLimiter(rate)
        self.local = threading.local()

    def _session(self) -> requests.Session:
        if not hasattr(self.local, "session"):
            self.local.session = requests.Session()
            self.local.session.headers.update(self.headers)
        return self.local.session

    def details(self, kind: str, media_id: int) -> Optional[dict]:
        append = MOVIE_APPEND if kind == "movie" else TV_APPEND
        url = f"{self.base_url}/{kind}/{media_id}"
        params = {"language": "fr-FR", "append_to_response": append}
        for attempt in range(5):
            self.limiter.wait()
            try:
                response = self._session().get(url, params=params, timeout=20)
            except requests.RequestException as error:
                log.warning("%s %s : %s (nouvel essai)", kind, media_id, error)
                time.sleep(2 * (attempt + 1))
                continue
            if response.status_code == 404:
                return None
            if response.status_code == 429:
                time.sleep(float(response.headers.get("Retry-After", 2)))
                continue
            if response.ok:
                return response.json()
            log.warning("%s %s : HTTP %s", kind, media_id, response.status_code)
            time.sleep(2 * (attempt + 1))
        return None


def download_export(kind: str, path: Optional[str]) -> bytes:
    if path:
        return Path(path).read_bytes()
    for url in export_urls(kind):
        response = requests.get(url, timeout=120)
        if response.ok:
            log.info("Export TMDB : %s", url)
            return response.content
    sys.exit(f"Aucun export TMDB disponible pour {kind} (essaie --export-file)")


def run(kind: str, args, tmdb: Tmdb, repo: Optional[TmdbImportRepository]) -> None:
    complete = repo.complete_ids(kind) if repo else set()
    with_credits = repo.ids_with_credits(kind) if repo else set()
    skip = complete if args.only_new else set()
    ids = select_ids(parse_export(download_export(kind, args.export_file)), args.limit, skip, args.min_popularity)
    log.info("%s : %d titres à traiter (%d déjà complets en base)", kind, len(ids), len(complete & set(ids)))

    to_rows = movie_rows if kind == "movie" else tv_rows
    stats = {"enregistrés": 0, "mis à jour": 0, "ignorés": 0, "erreurs": 0}
    started = time.monotonic()
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(tmdb.details, kind, media_id): media_id for media_id in ids}
        for done, future in enumerate(as_completed(futures), 1):
            media_id = futures[future]
            try:
                data = future.result()
                if not data or not is_usable(data):
                    stats["ignorés"] += 1
                else:
                    rows = to_rows(data)
                    keep_people = media_id in with_credits and not args.refresh_people
                    if repo:   # écriture dans le thread principal : une transaction à la fois
                        repo.save(rows, keep_people=keep_people)
                    stats["mis à jour" if keep_people else "enregistrés"] += 1
            except Exception as error:   # un titre en erreur ne doit pas arrêter tout l'import
                stats["erreurs"] += 1
                if repo:
                    repo.forget_cache()
                log.error("%s %s : %s", kind, media_id, error)
            if done % 250 == 0 or done == len(ids):
                elapsed = time.monotonic() - started
                log.info("%s : %d/%d (%.0f/s) %s", kind, done, len(ids), done / max(elapsed, 1e-6), stats)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--type", choices=["movie", "tv", "all"], default="movie")
    parser.add_argument("--limit", type=int, default=1000, help="nombre de titres les plus populaires")
    parser.add_argument("--min-popularity", type=float, default=0.0)
    parser.add_argument("--only-new", action="store_true", help="ignorer les titres déjà complets en base")
    parser.add_argument("--refresh-people", action="store_true", help="remplacer aussi crédits et mots-clés")
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--rate", type=float, default=20.0, help="requêtes TMDB par seconde")
    parser.add_argument("--export-file", help="fichier d'export déjà téléchargé (.json.gz)")
    parser.add_argument("--dry-run", action="store_true", help="appeler TMDB sans rien écrire en base")
    args = parser.parse_args()
    if args.export_file and args.type == "all":
        parser.error("--export-file s'utilise avec --type movie ou --type tv")

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    tmdb = Tmdb(args.rate)
    repo = None if args.dry_run else TmdbImportRepository()
    for kind in (["movie", "tv"] if args.type == "all" else [args.type]):
        run(kind, args, tmdb, repo)


if __name__ == "__main__":
    main()
