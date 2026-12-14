from dataclasses import dataclass


@dataclass(frozen=True)
class PopularTvList:
    page: int
    results: list[dict]
    total_pages: int
    total_results: int
