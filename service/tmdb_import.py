"""Import en masse depuis TMDB : choix des titres et transformation des réponses en lignes de base.

Aucun accès réseau ni base ici (testable seul). Le script scripts/import_tmdb.py s'occupe
des appels TMDB, et repository/tmdb_import_repository.py de l'écriture en base.

1. Les « Daily ID Exports » de TMDB donnent chaque jour tous les identifiants valides avec
   leur popularité : on garde les N titres les plus populaires (hors adulte / vidéo).
2. Un seul appel par titre (append_to_response) ramène fiche, casting, mots-clés et plateformes.
"""
import gzip
import json
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Dict, Iterable, List, Optional, Set

EXPORT_URL = "https://files.tmdb.org/p/exports/{kind}_ids_{day:%m_%d_%Y}.json.gz"
EXPORT_KINDS = {"movie": "movie", "tv": "tv_series"}
MOVIE_APPEND = "credits,keywords,watch/providers"
TV_APPEND = "aggregate_credits,keywords,watch/providers"
COUNTRY = "FR"
CAST_LIMIT = 20
# Métiers de l'équipe technique gardés (les autres alourdissent la base sans servir aux recos)
CREW_JOBS = {
    "Director", "Screenplay", "Writer", "Novel", "Story", "Original Music Composer",
    "Director of Photography", "Producer", "Executive Producer", "Creator",
}
CAST_JOB = "Actor"
CREDIT_CAST, CREDIT_CREW = 1, 2
VALID_GENDERS = {0, 1, 2, 3}


def export_urls(kind: str, today: Optional[date] = None, days_back: int = 3) -> List[str]:
    """URLs des exports du jour puis des jours précédents (celui du jour paraît vers 8 h UTC)."""
    today = today or date.today()
    return [EXPORT_URL.format(kind=EXPORT_KINDS[kind], day=today - timedelta(days=d)) for d in range(days_back + 1)]


def parse_export(raw: bytes) -> Iterable[dict]:
    """Une ligne JSON par titre (le fichier entier n'est pas un JSON valide)."""
    data = gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw
    for line in data.decode("utf-8").splitlines():
        line = line.strip()
        if line:
            yield json.loads(line)


def select_ids(entries: Iterable[dict], limit: int, skip: Set[int] = frozenset(),
               min_popularity: float = 0.0) -> List[int]:
    """Les `limit` titres les plus populaires, hors adulte, vidéo et titres à ignorer."""
    kept = [
        (float(e.get("popularity") or 0), int(e["id"]))
        for e in entries
        if "id" in e and not e.get("adult") and not e.get("video")
        and int(e["id"]) not in skip and float(e.get("popularity") or 0) >= min_popularity
    ]
    kept.sort(reverse=True)
    return [movie_id for _, movie_id in kept[:limit]]


def _date(value) -> Optional[date]:
    try:
        return date.fromisoformat(value) if value else None
    except ValueError:
        return None


def _unique(items: Iterable[dict]) -> List[dict]:
    """TMDB renvoie parfois deux fois le même genre ou mot-clé : un seul par id."""
    seen: Dict[int, dict] = {}
    for item in items:
        if "id" in item:
            seen.setdefault(item["id"], {"id": item["id"], "name": item.get("name") or str(item["id"])})
    return list(seen.values())


def _gender(value) -> Optional[int]:
    return value if value in VALID_GENDERS else None


@dataclass
class MediaRows:
    """Tout ce qu'il faut écrire pour un film ou une série."""
    kind: str                       # "movie" ou "tv"
    media: dict
    genres: List[dict] = field(default_factory=list)          # {id, name}
    keywords: List[dict] = field(default_factory=list)        # {id, name}
    people: Dict[int, dict] = field(default_factory=dict)     # id -> ligne person
    credits: List[dict] = field(default_factory=list)         # {person_id, type, job, character, order}
    creators: List[int] = field(default_factory=list)         # séries : tv_created_by
    providers: List[dict] = field(default_factory=list)       # {id, name, logo, display_priority}

    @property
    def id(self) -> int:
        return self.media["id"]


def _person(p: dict) -> dict:
    return {
        "id": p["id"],
        "name": p.get("name"),
        "gender": _gender(p.get("gender")),
        "known_for_department": p.get("known_for_department"),
        "profile_path": p.get("profile_path"),
        "adult": bool(p.get("adult")),
    }


def _providers(data: dict) -> List[dict]:
    """Plateformes en France : abonnement, gratuit, avec pub (pas la location / l'achat)."""
    country = ((data.get("watch/providers") or {}).get("results") or {}).get(COUNTRY) or {}
    seen: Dict[int, dict] = {}
    for kind in ("flatrate", "free", "ads"):
        for p in country.get(kind) or []:
            if "provider_id" in p:
                seen.setdefault(p["provider_id"], {
                    "id": p["provider_id"],
                    "name": p.get("provider_name") or str(p["provider_id"]),
                    "logo": p.get("logo_path"),
                    "display_priority": p.get("display_priority"),
                })
    return list(seen.values())


def is_usable(data: dict) -> bool:
    """Un titre sans affiche ni résumé n'apporte rien dans l'app."""
    return bool(data.get("id") and data.get("poster_path") and (data.get("overview") or "").strip())


def movie_rows(data: dict) -> MediaRows:
    rows = MediaRows("movie", {
        "id": data["id"],
        "adult": bool(data.get("adult")),
        "backdrop_path": data.get("backdrop_path"),
        "budget": data.get("budget"),
        "homepage": data.get("homepage"),
        "imdb_id": data.get("imdb_id"),
        "original_language": data.get("original_language"),
        "original_title": data.get("original_title"),
        "overview": data.get("overview"),
        "poster_path": data.get("poster_path"),
        "release_date": _date(data.get("release_date")),
        "revenue": data.get("revenue"),
        "runtime": data.get("runtime"),
        "status": data.get("status"),
        "tagline": data.get("tagline"),
        "title": data.get("title"),
        "popularity": data.get("popularity"),
        "video": bool(data.get("video")),
        "infos_complete": True,
    })
    rows.genres = _unique(data.get("genres") or [])
    rows.keywords = _unique((data.get("keywords") or {}).get("keywords") or [])
    credits = data.get("credits") or {}
    for c in sorted(credits.get("cast") or [], key=lambda c: c.get("order", 999))[:CAST_LIMIT]:
        rows.people[c["id"]] = _person(c)
        rows.credits.append({"person_id": c["id"], "type": CREDIT_CAST, "job": CAST_JOB,
                             "department": "Acting", "character": c.get("character"), "order": c.get("order")})
    seen = set()
    for c in credits.get("crew") or []:
        key = (c.get("id"), c.get("job"))
        if c.get("job") in CREW_JOBS and key not in seen:
            seen.add(key)
            rows.people[c["id"]] = _person(c)
            rows.credits.append({"person_id": c["id"], "type": CREDIT_CREW, "job": c["job"],
                                 "department": c.get("department"), "character": None, "order": None})
    rows.providers = _providers(data)
    return rows


def tv_rows(data: dict) -> MediaRows:
    rows = MediaRows("tv", {
        "id": data["id"],
        "adult": bool(data.get("adult")),
        "backdrop_path": data.get("backdrop_path"),
        "episode_run_time": data.get("episode_run_time") or None,
        "first_air_date": _date(data.get("first_air_date")),
        "homepage": data.get("homepage"),
        "in_production": data.get("in_production"),
        "languages": data.get("languages") or None,
        "last_air_date": _date(data.get("last_air_date")),
        "name": data.get("name"),
        "number_of_episodes": data.get("number_of_episodes"),
        "number_of_seasons": data.get("number_of_seasons"),
        "origin_country": data.get("origin_country") or None,
        "original_language": data.get("original_language"),
        "original_name": data.get("original_name"),
        "overview": data.get("overview"),
        "poster_path": data.get("poster_path"),
        "status": data.get("status"),
        "tagline": data.get("tagline"),
        "type": data.get("type"),
        "popularity": data.get("popularity"),
        "vote_average": data.get("vote_average"),
        "vote_count": data.get("vote_count"),
        "infos_complete": True,
    })
    rows.genres = _unique(data.get("genres") or [])
    # Les séries rangent leurs mots-clés sous « results » (les films sous « keywords »)
    rows.keywords = _unique((data.get("keywords") or {}).get("results") or [])
    cast = (data.get("aggregate_credits") or {}).get("cast") or []
    for c in sorted(cast, key=lambda c: c.get("order", 999))[:CAST_LIMIT]:
        roles = c.get("roles") or [{}]
        rows.people[c["id"]] = _person(c)
        rows.credits.append({"person_id": c["id"], "type": CREDIT_CAST, "job": CAST_JOB,
                             "department": "Acting", "character": roles[0].get("character"), "order": c.get("order")})
    for creator in data.get("created_by") or []:
        if "id" in creator:
            rows.people.setdefault(creator["id"], _person(creator))
            rows.creators.append(creator["id"])
            rows.credits.append({"person_id": creator["id"], "type": CREDIT_CREW, "job": "Creator",
                                 "department": "Writing", "character": None, "order": None})
    rows.providers = _providers(data)
    return rows
