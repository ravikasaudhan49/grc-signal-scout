"""Fetches a page and keeps its readable text, so quotes can be checked against what we really read.

Plain text, not markdown: markdown adds characters (`**`, `[link](...)`) that are not on the page.
PDFs are read too: regulator orders and stock-exchange filings are often published as PDF.
"""

import asyncio
import io
from typing import Protocol

import httpx
import trafilatura
from pypdf import PdfReader
from pypdf.errors import PyPdfError

from signal_scout.cache import Cache
from signal_scout.schemas import Page

# Many news sites refuse clients that do not look like a browser.
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/130.0 Safari/537.36"
}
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
MAX_TEASER_CHARS = 3_000  # a longer page that mentions subscribing still has a real article on it
MAX_PDF_PAGES = 40


class Fetcher(Protocol):
    async def fetch(self, url: str) -> Page: ...


class WebFetcher:
    def __init__(self, http: httpx.AsyncClient, cache: Cache):
        self.http = http
        self.cache = cache

    async def fetch(self, url: str) -> Page:
        """A cached page if we have one. Network failures are not cached, so they can be retried."""
        saved = self.cache.get("page", url)
        if saved is not None:
            return Page(**saved)
        try:
            page = await self._download(url)
        except httpx.HTTPError as error:
            return Page(url=url, error=f"network error: {type(error).__name__}")
        self.cache.put("page", url, page.model_dump())
        return page

    async def _download(self, url: str) -> Page:
        if not url.startswith(("http://", "https://")):
            return Page(url=url, error="not a web URL")
        response = await self.http.get(url, headers=HEADERS)
        if response.status_code >= 400:
            return Page(url=url, error=f"HTTP {response.status_code}")
        content_type = response.headers.get("content-type", "")
        # Parsing is slow, CPU-bound work: in a thread, it does not hold up the other companies.
        if "pdf" in content_type:
            return await asyncio.to_thread(read_pdf, url, response.content)
        if "html" in content_type:
            return await asyncio.to_thread(read_html, url, response.text)
        return Page(url=url, error=f"unsupported content: {content_type or 'unknown'}")


def read_html(url: str, html: str) -> Page:
    document = trafilatura.bare_extraction(html, include_comments=False, with_metadata=True)
    if document is None:
        return Page(url=url, error="no readable text")
    return checked(Page(url=url, text=document.text or "", published_date=document.date))


def read_pdf(url: str, content: bytes) -> Page:
    try:
        pages = PdfReader(io.BytesIO(content)).pages[:MAX_PDF_PAGES]
        return checked(Page(url=url, text="\n".join(page.extract_text() for page in pages)))
    except PyPdfError:
        return Page(url=url, error="unreadable PDF")


def checked(page: Page) -> Page:
    """Turns an empty page or a paywall teaser into an error, so it is never used as evidence."""
    if len(page.text) < MIN_TEXT_CHARS:
        return Page(url=page.url, error="no readable text")
    lowered = page.text.lower()
    if len(page.text) < MAX_TEASER_CHARS and any(marker in lowered for marker in PAYWALL_MARKERS):
        return Page(url=page.url, error="behind a paywall or login")
    return page
