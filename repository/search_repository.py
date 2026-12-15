from concurrent.futures import ThreadPoolExecutor
from typing import List, Dict, Any, Optional, Set, Tuple

from database.db import SessionLocal
from domain.interfaces.repositories.i_search_repository import ISearchRepository
from domain.models.user import UserSearchResult
from utils.tmdb_service import call_tmdb_api
from database.models import User as DBUser


class SearchRepository(ISearchRepository):

    def search_all(self, search_term: str, providers: Optional[List[int]] = None, include_adult: bool = False) -> Dict[str, List[Dict[str, Any]]]:
        # The 4 searches are independent: they run in parallel instead of one after the other
        with ThreadPoolExecutor(max_workers=4) as executor:
            movies = executor.submit(self.search_movies, search_term, providers, include_adult)
            tv = executor.submit(self.search_tv, search_term, providers, include_adult)
            people = executor.submit(self.search_actors, search_term, include_adult)
            users = executor.submit(self.search_users, search_term)

        return {
            "movies": movies.result(),
            "people": people.result(),
            "tv": tv.result(),
            "users": users.result(),
        }

    def search_movies(self, search_term: str, providers: Optional[List[int]] = None, include_adult: bool = False) -> List[Dict[str, Any]]:
        adult_str = "true" if include_adult else "false"
        endpoint = f"/search/movie?query={search_term}&language=fr-FR&page=1&include_adult={adult_str}"
        result = call_tmdb_api(endpoint)

        movies = []
        if "results" in result:
            candidates = [item for item in result["results"]
                          if item.get("poster_path") and item.get("overview", "").strip()]

            # If providers filter is active, keep only the movies available on one of the selected providers
            if providers:
                available = self._available_on_providers([("movie", item.get("id")) for item in candidates], providers)
                candidates = [item for item in candidates if ("movie", item.get("id")) in available]

            for item in candidates:
                movies.append({
                    "id": item.get("id"),
                    "title": item.get("title", ""),
                    "poster_path": item.get("poster_path"),
                    "release_date": item.get("release_date", ""),
                    "overview": item.get("overview", ""),
                    "vote_average": item.get("vote_average", 0),
                    "media_type": "movie",
                    "original_title": item.get("original_title", ""),
                    "popularity": item.get("popularity", 0),
                })

        movies.sort(key=lambda x: x['popularity'], reverse=True)

        return movies

    def search_tv(self, search_term: str, providers: Optional[List[int]] = None, include_adult: bool = False) -> List[Dict[str, Any]]:
        adult_str = "true" if include_adult else "false"
        endpoint = f"/search/tv?query={search_term}&language=fr-FR&page=1&include_adult={adult_str}"
        result = call_tmdb_api(endpoint)

        series = []
        if "results" in result:
            candidates = [item for item in result["results"]
                          if item.get("poster_path") and item.get("overview", "").strip()]

            # If providers filter is active, keep only the series available on one of the selected providers
            if providers:
                available = self._available_on_providers([("tv", item.get("id")) for item in candidates], providers)
                candidates = [item for item in candidates if ("tv", item.get("id")) in available]

            for item in candidates:
                series.append({
                    "id": item.get("id"),
                    "name": item.get("name", ""),
                    "original_name": item.get("original_name", ""),
                    "poster_path": item.get("poster_path"),
                    "first_air_date": item.get("first_air_date", ""),
                    "overview": item.get("overview", ""),
                    "vote_average": item.get("vote_average", 0),
                    "media_type": "tv",
                    "popularity": item.get("popularity", 0),
                })

        series.sort(key=lambda x: x['popularity'], reverse=True)

        return series

    def search_actors(self, search_term: str, include_adult: bool = False) -> List[Dict[str, Any]]:
        people = []
        seen_ids = set()
        adult_str = "true" if include_adult else "false"

        for page in range(1, 6):
            endpoint = f"/search/person?query={search_term}&language=fr-FR&page={page}&include_adult={adult_str}"
            result = call_tmdb_api(endpoint)

            if "results" not in result or not result["results"]:
                break

            for item in result["results"]:
                name = item.get("name", "")
                profile_path = item.get("profile_path")

                if not profile_path:
                    continue
                if len(name.strip().split()) < 2:
                    continue

                if item.get("id") in seen_ids:
                    continue
                seen_ids.add(item.get("id"))

                person = {
                    "id": item.get("id"),
                    "name": item.get("name", ""),
                    "profile_path": item.get("profile_path"),
                    "known_for_department": item.get("known_for_department", ""),
                    "media_type": "person",
                    "popularity": item.get("popularity", 0),
                }

                # Include known_for movies/shows
                known_for = []
                for known_item in item.get("known_for", []):
                    media_title = known_item.get("title") if known_item.get(
                        "media_type") == "movie" else known_item.get("name")
                    known_for.append({
                        "id": known_item.get("id"),
                        "title": media_title,
                        "media_type": known_item.get("media_type")
                    })

                person["known_for"] = known_for
                people.append(person)

            total_pages = result.get("total_pages", 1)
            if page >= total_pages or len(people) >= 20:
                break
        
        people.sort(key=lambda x: x['popularity'], reverse=True)
        return people


    def search_users(self, search_term: str) -> List[UserSearchResult]:
        users: List[UserSearchResult] = []
        try:
            with SessionLocal() as session:
                query_result = session.query(DBUser).filter((DBUser.username.ilike(f'%{search_term}%'))
                                                            & (DBUser.is_private == False)
                                                            & DBUser.is_verified).all()

                if query_result is not None:
                    for result in query_result:
                        users.append(UserSearchResult(
                            id=result.id,
                            username=result.username,
                            profile_picture_path=result.profile_picture_path
                        ))

        except Exception as e:
            print(e)

        return users

    
    def search_suggestions(self, search_term: str, providers: Optional[List[int]] = None, include_adult: bool = False) -> List[Dict[str, Any]]:
        adult_str = "true" if include_adult else "false"
        endpoint = f"/search/multi?query={search_term}&language=fr-FR&page=1&include_adult={adult_str}"
        results = call_tmdb_api(endpoint)

        suggestions = []

        if "results" in results:
            # If providers filter is active, check in parallel which movies and series are available
            available = set()
            if providers:
                to_check = [(item.get("media_type"), item.get("id")) for item in results["results"]
                            if item.get("media_type") in ["movie", "tv"] and item.get("poster_path")]
                available = self._available_on_providers(to_check, providers)

            for item in results["results"]:
                media_type = item.get("media_type")
                if media_type not in ["movie", "tv", "person"]:
                    continue

                if media_type == "movie":

                    if not item.get("poster_path"):
                        continue

                    if providers and ("movie", item.get("id")) not in available:
                        continue

                    suggestions.append({
                        "id": item.get("id"),
                        "title": item.get("title", ""),
                        "original_title": item.get("original_title", ""),
                        "poster_path": item.get("poster_path"),
                        "media_type": "movie",
                        "popularity": item.get("popularity", 0),
                        "release_date": item.get("release_date", "")
                    })
                elif media_type == "tv":

                    if not item.get("poster_path"):
                        continue

                    if providers and ("tv", item.get("id")) not in available:
                        continue

                    suggestions.append({
                        "id": item.get("id"),
                        "name": item.get("name", ""),
                        "original_name": item.get("original_name", ""),
                        "poster_path": item.get("poster_path"),
                        "media_type": "tv",
                        "popularity": item.get("popularity", 0),
                        "first_air_date": item.get("first_air_date", "")
                    })
                elif media_type == "person":

                    if not item.get("profile_path"):
                        continue

                    if len(item.get("name", "").strip().split()) < 2:
                        continue

                    suggestions.append({
                        "id": item.get("id"),
                        "name": item.get("name", ""),
                        "profile_path": item.get("profile_path"),
                        "media_type": "person",
                        "popularity": item.get("popularity", 0),
                        "known_for_department": item.get("known_for_department", ""),
                    })

        suggestions.sort(key=lambda x: x['popularity'], reverse=True)

        seen_titles = set()
        unique_suggestions = []
        for item in suggestions:
            title = (item.get("title") or item.get("name", ""))
            if title not in seen_titles:
                seen_titles.add(title)
                unique_suggestions.append(item)
            if len(unique_suggestions) == 5:
                break

        return unique_suggestions

    def _available_on_providers(self, candidates: List[Tuple[str, int]], providers: List[int]) -> Set[Tuple[str, int]]:
        """
        Checks in parallel which medias are available on at least one of the requested providers
        (one TMDB call per media, so they are not made one after the other)
        :param candidates: list of (media_type, media_id), media_type being "movie" or "tv"
        :param providers: the ids of the requested providers
        :return: the set of the (media_type, media_id) available on one of the providers
        """
        wanted = set(providers)

        def is_available(candidate: Tuple[str, int]) -> bool:
            media_type, media_id = candidate
            return bool(wanted & {p.get("id") for p in self._get_providers(media_type, media_id)})

        with ThreadPoolExecutor(max_workers=10) as executor:
            flags = list(executor.map(is_available, candidates))

        return {candidate for candidate, available in zip(candidates, flags) if available}

    def _get_providers(self, media_type: str, media_id: int) -> List[Dict[str, Any]]:
        """
        Helper method to get the French providers of a movie or a series
        :param media_type: "movie" or "tv"
        """
        endpoint = f"/{media_type}/{media_id}/watch/providers"
        result = call_tmdb_api(endpoint)

        providers = []
        if "results" in result and "FR" in result["results"]:
            # Get the French providers
            fr_providers = result["results"]["FR"]

            # Combine all types of providers (flatrate, rent, buy)
            all_providers = []
            if "flatrate" in fr_providers:
                all_providers.extend(fr_providers["flatrate"])
            if "rent" in fr_providers:
                all_providers.extend(fr_providers["rent"])
            if "buy" in fr_providers:
                all_providers.extend(fr_providers["buy"])

            # Remove duplicates by provider_id
            seen_ids = set()
            for provider in all_providers:
                if provider["provider_id"] not in seen_ids:
                    seen_ids.add(provider["provider_id"])
                    providers.append({
                        "id": provider.get("provider_id"),
                        "name": provider.get("provider_name", ""),
                        "logo_path": provider.get("logo_path")
                    })

        return providers