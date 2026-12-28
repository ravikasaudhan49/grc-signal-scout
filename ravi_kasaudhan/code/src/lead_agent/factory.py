"""Builds the clients from settings. The only place that knows which providers we use."""

from lead_agent.cache import Cache
from lead_agent.clients.fetcher import Fetcher, WebFetcher
from lead_agent.clients.llm import GeminiClient, LLMClient
from lead_agent.clients.search import SearchClient, TavilySearch
from lead_agent.config import Settings


def build_llm(settings: Settings, cache: Cache) -> LLMClient:
    return GeminiClient(settings.gemini_api_key, settings.model, settings.temperature, cache)


def build_search(settings: Settings, cache: Cache) -> SearchClient:
    window = (settings.window_start, settings.run_date)
    return TavilySearch(settings.tavily_api_key, cache, settings.search_results, window)


def build_fetcher(cache: Cache) -> Fetcher:
    return WebFetcher(cache)
