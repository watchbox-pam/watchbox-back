from typing import Optional

from domain.interfaces.repositories.i_tv_repository import ITvRepository
from domain.models.tv import PopularTvList
from utils.tmdb_service import call_tmdb_api


class TvRepository(ITvRepository):
    def find_by_id(self, tv_id: int, include_adult: bool) -> Optional[dict]:
        # One TMDB call for the series and everything the detail page needs
        appended = "aggregate_credits,videos,watch/providers,content_ratings"
        endpoint = f"/tv/{tv_id}?language=fr-FR&append_to_response={appended}&include_video_language=fr,en"

        result = call_tmdb_api(endpoint)
        if not result or "id" not in result:
            return None
        if result.get("adult") and not include_adult:
            return None

        return result

    def find_season(self, tv_id: int, season_number: int) -> Optional[dict]:
        # The season, its episodes, trailer and casting in one TMDB call
        endpoint = (f"/tv/{tv_id}/season/{season_number}?language=fr-FR"
                    f"&append_to_response=aggregate_credits,videos&include_video_language=fr,en")

        result = call_tmdb_api(endpoint)
        if not result or "id" not in result:
            return None

        return result

    def find_episode(self, tv_id: int, season_number: int, episode_number: int) -> Optional[dict]:
        # The episode, its credits (cast, guest stars, crew) and videos in one TMDB call
        endpoint = (f"/tv/{tv_id}/season/{season_number}/episode/{episode_number}?language=fr-FR"
                    f"&append_to_response=credits,videos&include_video_language=fr,en")

        result = call_tmdb_api(endpoint)
        if not result or "id" not in result:
            return None

        return result

    def find_by_time_window(self, time_window: str, page: int, include_adult: bool) -> Optional[PopularTvList]:
        endpoint = f"/trending/tv/{time_window}?page={page}&language=fr-FR"

        result = call_tmdb_api(endpoint)
        if not result or "results" not in result:
            return None

        results = result["results"] if include_adult else [r for r in result["results"] if not r.get("adult")]

        return PopularTvList(
            page=result["page"],
            results=results,
            total_pages=result["total_pages"],
            total_results=result["total_results"]
        )

    def find_by_genre(self, genre: int, include_adult: bool) -> Optional[PopularTvList]:
        # The most popular series of a genre (TMDB series genres, e.g. 10759 = Action & Adventure)
        adult_str = "true" if include_adult else "false"
        endpoint = (f"/discover/tv?with_genres={genre}&include_adult={adult_str}"
                    f"&language=fr-FR&page=1&sort_by=popularity.desc")

        result = call_tmdb_api(endpoint)
        if not result or "results" not in result:
            return None

        results = result["results"] if include_adult else [r for r in result["results"] if not r.get("adult")]

        return PopularTvList(
            page=result["page"],
            results=results,
            total_pages=result["total_pages"],
            total_results=result["total_results"]
        )
