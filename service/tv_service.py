from concurrent.futures import ThreadPoolExecutor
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

    def find_season(self, tv_id: int, season_number: int, include_adult: bool) -> Optional[dict]:
        # The series gives what the season doesn't have: its name, genres and age rating.
        # It also applies the adult filter: no season of an adult series if adult content is off.
        with ThreadPoolExecutor() as executor:
            f_season = executor.submit(self.repository.find_season, tv_id, season_number)
            f_tv = executor.submit(self.repository.find_by_id, tv_id, include_adult)

        season = f_season.result()
        tv = f_tv.result()
        if not season or not tv:
            return None

        episodes = [self._episode(e) for e in season.get("episodes") or []]
        air_dates = [e["air_date"] for e in episodes if e["air_date"]]
        # Neighbours among the seasons shown on the series page (specials left out)
        numbers = sorted(s["season_number"] for s in self._seasons(tv))
        previous_season = max((n for n in numbers if n < season_number), default=None)
        next_season = min((n for n in numbers if n > season_number), default=None)

        return {
            "id": season["id"],
            "tv_id": tv_id,
            "season_number": season.get("season_number"),
            "name": season.get("name"),
            "overview": season.get("overview"),
            "poster_path": season.get("poster_path"),
            "air_date": season.get("air_date"),
            "vote_average": season.get("vote_average"),
            "serie_name": tv.get("name"),
            "genres": tv.get("genres") or [],
            "age_restriction": self._age_restriction(tv),
            "first_episode_date": min(air_dates) if air_dates else None,
            "last_episode_date": max(air_dates) if air_dates else None,
            "total_runtime": sum(e["runtime"] or 0 for e in episodes),
            "episodes": episodes,
            "casting": self._casting(season),
            "video_key": self._trailer_key(season),
            "previous_season": previous_season,
            "next_season": next_season,
        }

    def find_episode(self, tv_id: int, season_number: int, episode_number: int, include_adult: bool) -> Optional[dict]:
        # The series and the season give the context: names, age rating, previous / next episode.
        # The series also applies the adult filter, like for its seasons.
        with ThreadPoolExecutor() as executor:
            f_episode = executor.submit(self.repository.find_episode, tv_id, season_number, episode_number)
            f_season = executor.submit(self.repository.find_season, tv_id, season_number)
            f_tv = executor.submit(self.repository.find_by_id, tv_id, include_adult)

        episode = f_episode.result()
        season = f_season.result() or {}
        tv = f_tv.result()
        if not episode or not tv:
            return None

        credits = episode.get("credits") or {}
        crew = credits.get("crew") or episode.get("crew") or []
        episode_count = len(season.get("episodes") or [])

        return {
            **self._episode(episode),
            "tv_id": tv_id,
            "season_number": season_number,
            "vote_count": episode.get("vote_count"),
            "serie_name": tv.get("name"),
            "season_name": season.get("name"),
            "age_restriction": self._age_restriction(tv),
            "directors": [c for c in crew if c.get("job") == "Director"],
            "writers": [c for c in crew if c.get("job") in ("Writer", "Screenplay", "Teleplay", "Story")],
            "casting": (credits.get("cast") or [])[:CASTING_SIZE],
            "guest_stars": (credits.get("guest_stars") or episode.get("guest_stars") or [])[:CASTING_SIZE],
            "video_key": self._trailer_key(episode),
            "previous_episode": episode_number - 1 if episode_number > 1 else None,
            "next_episode": episode_number + 1 if episode_number < episode_count else None,
        }

    def find_by_genre(self, genre: int, include_adult: bool) -> Optional[PopularTvList]:
        return self.repository.find_by_genre(genre, include_adult)

    def find_by_time_window(self, time_window: str, page: int, include_adult: bool) -> Optional[PopularTvList]:
        return self.repository.find_by_time_window(time_window, page, include_adult)

    @staticmethod
    def _episode(episode: dict) -> dict:
        # crew and guest_stars are left out: the season page doesn't show them
        return {
            "id": episode["id"],
            "episode_number": episode.get("episode_number"),
            "name": episode.get("name"),
            "overview": episode.get("overview"),
            "still_path": episode.get("still_path"),
            "air_date": episode.get("air_date"),
            "runtime": episode.get("runtime"),
            "vote_average": episode.get("vote_average"),
        }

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
