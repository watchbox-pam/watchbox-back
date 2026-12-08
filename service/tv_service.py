from typing import Optional

from domain.interfaces.repositories.i_tv_repository import ITvRepository
from domain.interfaces.services.i_tv_service import ITvService
from domain.models.tv import PopularTvList
from service.movie_service import PROVIDER_FALLBACK_URLS

CASTING_SIZE = 20


class TvService(ITvService):
    def __init__(self, repository: ITvRepository):
        self.repository = repository

    def find_by_id(self, tv_id: int, include_adult: bool) -> Optional[dict]:
        tv = self.repository.find_by_id(tv_id, include_adult)
        if not tv:
            return None

        return {
            "id": tv["id"],
            "name": tv.get("name"),
            "original_name": tv.get("original_name"),
            "overview": tv.get("overview"),
            "backdrop_path": tv.get("backdrop_path"),
            "poster_path": tv.get("poster_path"),
            "first_air_date": tv.get("first_air_date"),
            "last_air_date": tv.get("last_air_date"),
            "in_production": tv.get("in_production"),
            "status": tv.get("status"),
            "number_of_seasons": tv.get("number_of_seasons"),
            "number_of_episodes": tv.get("number_of_episodes"),
            "episode_run_time": tv.get("episode_run_time") or [],
            "genres": tv.get("genres") or [],
            "vote_average": tv.get("vote_average"),
            "seasons": self._seasons(tv),
            "created_by": tv.get("created_by") or [],
            "casting": self._casting(tv),
            "age_restriction": self._age_restriction(tv),
            "video_key": self._trailer_key(tv),
            **self._providers(tv),
        }

    def find_by_time_window(self, time_window: str, page: int, include_adult: bool) -> Optional[PopularTvList]:
        return self.repository.find_by_time_window(time_window, page, include_adult)

    @staticmethod
    def _seasons(tv: dict) -> list[dict]:
        # "Season 0" holds the specials: it's left out
        return [s for s in tv.get("seasons") or [] if s.get("season_number", 0) > 0]

    @staticmethod
    def _casting(tv: dict) -> list[dict]:
        # aggregate_credits gives every role played across all seasons; keep the main one
        cast = (tv.get("aggregate_credits") or {}).get("cast") or []
        return [
            {**person, "character": (person.get("roles") or [{}])[0].get("character")}
            for person in cast[:CASTING_SIZE]
        ]

    @staticmethod
    def _age_restriction(tv: dict) -> Optional[str]:
        ratings = (tv.get("content_ratings") or {}).get("results") or []
        fr = next((r for r in ratings if r.get("iso_3166_1") == "FR"), None)
        return fr.get("rating") or None if fr else None

    @staticmethod
    def _trailer_key(tv: dict) -> Optional[str]:
        videos = (tv.get("videos") or {}).get("results") or []
        youtube = [v for v in videos if v.get("site") == "YouTube"]
        video = next((v for v in youtube if v.get("type") == "Trailer"), None) \
            or next((v for v in youtube if v.get("type") == "Teaser"), None)
        return video["key"] if video else None

    @staticmethod
    def _providers(tv: dict) -> dict:
        fr_data = ((tv.get("watch/providers") or {}).get("results") or {}).get("FR", {})
        providers_link = fr_data.get("link")

        seen = set()
        providers = []
        for p in [*fr_data.get("flatrate", []), *fr_data.get("rent", []), *fr_data.get("buy", [])]:
            if p["provider_id"] in seen:
                continue
            seen.add(p["provider_id"])
            web_url = PROVIDER_FALLBACK_URLS.get(p["provider_id"], providers_link)
            providers.append({**p, "deeplink_android": web_url, "deeplink_ios": web_url, "web_url": web_url})

        return {"providers": providers, "providers_link": providers_link}
