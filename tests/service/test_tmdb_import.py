import gzip
from datetime import date

from service.tmdb_import import (
    CREDIT_CAST, CREDIT_CREW, export_urls, is_usable, movie_rows, parse_export, select_ids, tv_rows,
)

EXPORT = (
    b'{"adult":false,"id":1,"original_title":"A","popularity":5.0,"video":false}\n'
    b'{"adult":false,"id":2,"original_title":"B","popularity":50.0,"video":false}\n'
    b'{"adult":true,"id":3,"original_title":"C","popularity":99.0,"video":false}\n'
    b'{"adult":false,"id":4,"original_title":"D","popularity":20.0,"video":true}\n'
    b'{"adult":false,"id":5,"original_title":"E","popularity":30.0,"video":false}\n'
)

MOVIE = {
    "id": 10, "title": "Film", "original_title": "Film", "overview": "Un résumé.", "poster_path": "/p.jpg",
    "release_date": "2024-05-01", "runtime": 110, "popularity": 12.5, "adult": False, "video": False,
    "genres": [{"id": 35, "name": "Comédie"}],
    "keywords": {"keywords": [{"id": 1, "name": "heist"}]},
    "credits": {
        "cast": [{"id": 100 + i, "name": f"Acteur {i}", "gender": 2, "order": i, "character": f"Rôle {i}"}
                 for i in range(25)],
        "crew": [
            {"id": 200, "name": "Réal", "job": "Director", "department": "Directing", "gender": 1},
            {"id": 200, "name": "Réal", "job": "Director", "department": "Directing", "gender": 1},
            {"id": 201, "name": "Machino", "job": "Grip", "department": "Crew", "gender": 2},
        ],
    },
    "watch/providers": {"results": {
        "FR": {"flatrate": [{"provider_id": 8, "provider_name": "Netflix", "logo_path": "/n.jpg"}],
               "rent": [{"provider_id": 2, "provider_name": "Apple TV"}],
               "ads": [{"provider_id": 8, "provider_name": "Netflix"}]},
        "US": {"flatrate": [{"provider_id": 15, "provider_name": "Hulu"}]},
    }},
}


def test_select_ids_keeps_most_popular_without_adult_video_or_skipped():
    entries = list(parse_export(gzip.compress(EXPORT)))
    assert select_ids(entries, limit=2) == [2, 5]
    assert select_ids(entries, limit=10, skip={2}) == [5, 1]
    assert select_ids(entries, limit=10, min_popularity=10) == [2, 5]


def test_parse_export_accepts_plain_text_too():
    assert [e["id"] for e in parse_export(EXPORT)] == [1, 2, 3, 4, 5]


def test_export_urls_try_today_then_previous_days():
    urls = export_urls("tv", today=date(2026, 12, 31), days_back=1)
    assert urls == ["https://files.tmdb.org/p/exports/tv_series_ids_12_31_2026.json.gz",
                    "https://files.tmdb.org/p/exports/tv_series_ids_12_30_2026.json.gz"]


def test_movie_rows():
    rows = movie_rows(MOVIE)
    assert rows.media["release_date"] == date(2024, 5, 1) and rows.media["infos_complete"]
    assert rows.genres == [{"id": 35, "name": "Comédie"}]
    assert rows.keywords == [{"id": 1, "name": "heist"}]
    cast = [c for c in rows.credits if c["type"] == CREDIT_CAST]
    crew = [c for c in rows.credits if c["type"] == CREDIT_CREW]
    assert len(cast) == 20 and cast[0]["character"] == "Rôle 0"          # 20 premiers acteurs
    assert [(c["person_id"], c["job"]) for c in crew] == [(200, "Director")]  # sans doublon, sans « Grip »
    assert 201 not in rows.people and rows.people[200]["gender"] == 1
    assert rows.providers == [{"id": 8, "name": "Netflix", "logo": "/n.jpg", "display_priority": None}]


def test_tv_rows_use_aggregate_credits_results_keywords_and_creators():
    rows = tv_rows({
        "id": 7, "name": "Série", "overview": "Résumé", "poster_path": "/s.jpg", "first_air_date": "",
        "genres": [{"id": 18, "name": "Drame"}],
        "keywords": {"results": [{"id": 3, "name": "family"}]},
        "aggregate_credits": {"cast": [{"id": 1, "name": "A", "order": 0, "roles": [{"character": "X"}]}]},
        "created_by": [{"id": 9, "name": "Créatrice", "gender": 1}],
        "watch/providers": {"results": {}},
    })
    assert rows.media["first_air_date"] is None
    assert rows.keywords == [{"id": 3, "name": "family"}]
    assert rows.credits[0]["character"] == "X" and rows.creators == [9]
    assert {c["job"] for c in rows.credits} == {"Actor", "Creator"} and rows.providers == []


def test_is_usable_requires_poster_and_overview():
    assert is_usable(MOVIE)
    assert not is_usable({**MOVIE, "poster_path": None})
    assert not is_usable({**MOVIE, "overview": "  "})


def test_duplicate_genres_and_keywords_are_merged():
    rows = tv_rows({
        "id": 34768, "name": "S", "overview": "R", "poster_path": "/p.jpg",
        "genres": [{"id": 16, "name": "Animation"}, {"id": 10759, "name": "Action & Adventure"},
                   {"id": 10759, "name": "Action & Adventure"}],
        "keywords": {"results": [{"id": 1, "name": "a"}, {"id": 1, "name": "a"}]},
    })
    assert [g["id"] for g in rows.genres] == [16, 10759]
    assert [k["id"] for k in rows.keywords] == [1]
