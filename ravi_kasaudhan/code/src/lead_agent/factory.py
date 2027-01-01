"""Opens the clients a run needs. The only place that knows which providers we use."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx

from lead_agent.cache import Cache
from lead_agent.clients.fetcher import WebFetcher
from lead_agent.clients.llm import GeminiClient
from lead_agent.clients.search import TavilySearch
from lead_agent.config import Settings
from lead_agent.context import Clients

HTTP_TIMEOUT_SECONDS = 20


@asynccontextmanager
async def open_clients(settings: Settings) -> AsyncIterator[Clients]:
    cache = Cache(settings.cache_dir)
    window = (settings.window_start, settings.run_date)
    async with httpx.AsyncClient(follow_redirects=True, timeout=HTTP_TIMEOUT_SECONDS) as http:
        yield Clients(
            llm=GeminiClient(http, settings.gemini_api_key, settings.model, cache),
            search=TavilySearch(http, settings.tavily_api_key, cache, settings.search_results, window),
            fetcher=WebFetcher(http, cache),
        )
