"""Fetches a page and keeps its readable text, so quotes can be checked against what we really read.

Plain text, not markdown: markdown adds characters (`**`, `[link](...)`) that are not on the page.
PDFs are read too: regulator orders and stock-exchange filings are often published as PDF.
"""

import io
from typing import Protocol

import httpx
import trafilatura
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from lead_agent.cache import Cache
from lead_agent.schemas import Page

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/130.0 Safari/537.36"
)
PAYWALL_MARKERS = [
    "subscribe to continue",
    "subscribe to read",
    "sign in to continue",
    "log in to continue",
    "login to continue",
    "create a free account to continue",
    "this content is for subscribers",
]
MIN_TEXT_CHARS = 200
MAX_PDF_PAGES = 40


class Fetcher(Protocol):
    async def fetch(self, url: str) -> Page: ...

    async def close(self) -> None: ...


class WebFetcher:
    def __init__(self, cache: Cache, timeout: float = 20.0):
        self.cache = cache
        self.client = httpx.AsyncClient(
            follow_redirects=True, timeout=timeout, headers={"User-Agent": USER_AGENT}
        )

    async def fetch(self, url: str) -> Page:
        """A cached page if we have one. Network failures are not cached, so they can be retried."""
        cached = self.cache.get("page", url)
        if cached is not None:
            return Page(**cached)
        try:
            page = await self._download(url)
        except httpx.HTTPError as error:
            return Page(url=url, error=f"network error: {type(error).__name__}")
        self.cache.put("page", url, page.model_dump())
        return page

    async def close(self) -> None:
        await self.client.aclose()

    async def _download(self, url: str) -> Page:
        if not url.startswith(("http://", "https://")):
            return Page(url=url, error="not a web URL")
        response = await self.client.get(url)
        if response.status_code >= 400:
            return Page(url=url, error=f"HTTP {response.status_code}")
        content_type = response.headers.get("content-type", "")
        if "pdf" in content_type:
            return read_pdf(url, response.content)
        if "html" in content_type:
            return read_html(url, response.text)
        return Page(url=url, error=f"unsupported content: {content_type or 'unknown'}")


def read_html(url: str, html: str) -> Page:
    text = trafilatura.extract(html, include_comments=False, include_tables=True) or ""
    metadata = trafilatura.extract_metadata(html)
    return checked(Page(url=url, text=text, published_date=metadata.date if metadata else None))


def read_pdf(url: str, content: bytes) -> Page:
    try:
        reader = PdfReader(io.BytesIO(content))
        text = "\n".join(page.extract_text() or "" for page in reader.pages[:MAX_PDF_PAGES])
    except PdfReadError:
        return Page(url=url, error="unreadable PDF")
    return checked(Page(url=url, text=text))


def checked(page: Page) -> Page:
    """Turns an empty page or a paywall teaser into an error, so it is never used as evidence."""
    if len(page.text) < MIN_TEXT_CHARS:
        return Page(url=page.url, error="no readable text")
    lowered = page.text.lower()
    if len(page.text) < 3_000 and any(marker in lowered for marker in PAYWALL_MARKERS):
        return Page(url=page.url, error="behind a paywall or login")
    return page
