"""Web search. Tavily today; anything with a `search` method can replace it."""

from datetime import date
from typing import Protocol

import httpx

from signal_scout.cache import Cache
from signal_scout.schemas import SearchResult

TAVILY_URL = "https://api.tavily.com/search"


class SearchClient(Protocol):
    async def search(self, query: str, recent: bool) -> list[SearchResult]: ...


class TavilySearch:
    def __init__(
        self, http: httpx.AsyncClient, api_key: str, cache: Cache, max_results: int, window: tuple[date, date]
    ):
        self.http = http
        self.headers = {"Authorization": f"Bearer {api_key}"}
        self.cache = cache
        self.max_results = max_results
        self.start, self.end = (day.isoformat() for day in window)

    async def search(self, query: str, recent: bool) -> list[SearchResult]:
        """`recent` keeps only pages published in our 12-month window (counted from the run date, not
        today). This narrows the search; the real date check is on the event date read from the page."""
        request = {"query": query, "max_results": self.max_results}
        if recent:
            request |= {"start_date": self.start, "end_date": self.end}
        results = self.cache.get("search", request)
        if results is None:
            response = await self.http.post(TAVILY_URL, json=request, headers=self.headers)
            response.raise_for_status()
            results = response.json()["results"]
            self.cache.put("search", request, results)
        return [
            SearchResult(title=item.get("title") or "", url=item["url"], snippet=item.get("content") or "")
            for item in results
        ]
