"""Web search. Tavily today; anything with a `search` method can replace it."""

from datetime import date
from typing import Protocol

from tavily import AsyncTavilyClient

from lead_agent.cache import Cache
from lead_agent.schemas import SearchResult


class SearchClient(Protocol):
    async def search(self, query: str, recent: bool) -> list[SearchResult]: ...


class TavilySearch:
    def __init__(self, api_key: str, cache: Cache, max_results: int, window: tuple[date, date]):
        self.client = AsyncTavilyClient(api_key=api_key)
        self.cache = cache
        self.max_results = max_results
        self.start, self.end = (day.isoformat() for day in window)

    async def search(self, query: str, recent: bool) -> list[SearchResult]:
        """`recent` keeps only pages published in our 12-month window (counted from the run date, not
        today). This narrows the search; the real date check is on the event date read from the page."""
        dates = {"start_date": self.start, "end_date": self.end} if recent else {}
        key = {"query": query, "max_results": self.max_results, **dates}
        cached = self.cache.get("search", key)
        if cached is None:
            response = await self.client.search(query, max_results=self.max_results, **dates)
            cached = response["results"]
            self.cache.put("search", key, cached)
        return [
            SearchResult(
                title=item.get("title", ""),
                url=item["url"],
                snippet=item.get("content", ""),
            )
            for item in cached
        ]
