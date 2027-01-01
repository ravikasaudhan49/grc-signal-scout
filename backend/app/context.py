"""What every part of a run shares, passed around as one object, and how its clients are opened.

The only place that knows which providers we use.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass

import httpx

from app.cache import Cache
from app.clients.fetcher import Fetcher, WebFetcher
from app.clients.llm import GeminiClient, LLMClient
from app.clients.search import SearchClient, TavilySearch
from app.config import Settings
from app.schemas import CrmAccount, CrmStatus
from app.tracing import RunLog

HTTP_TIMEOUT_SECONDS = 20


@dataclass(frozen=True)
class Clients:
    llm: LLMClient
    search: SearchClient
    fetcher: Fetcher


@dataclass(frozen=True)
class RunContext:
    settings: Settings
    clients: Clients
    accounts: list[CrmAccount]
    log: RunLog

    @property
    def customers(self) -> list[CrmAccount]:
        return [account for account in self.accounts if account.status == CrmStatus.CUSTOMER]


@asynccontextmanager
async def open_clients(settings: Settings) -> AsyncIterator[Clients]:
    cache = Cache(settings.cache_dir, settings.cache_days)
    window = (settings.window_start, settings.run_date)
    async with httpx.AsyncClient(follow_redirects=True, timeout=HTTP_TIMEOUT_SECONDS) as http:
        yield Clients(
            llm=GeminiClient(http, settings.gemini_api_key, settings.model, cache),
            search=TavilySearch(http, settings.tavily_api_key, cache, settings.search_results, window),
            fetcher=WebFetcher(http, cache),
        )
