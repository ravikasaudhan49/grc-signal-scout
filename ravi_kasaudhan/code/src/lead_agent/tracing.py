"""Per-company counters for the Trace tab, and a JSONL log of every step of a run."""

import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from lead_agent.clients.llm import Reply
from lead_agent.schemas import Page


@dataclass
class Trace:
    company_id: str
    searches: int = 0
    pages_read: int = 0
    input_tokens: int = 0
    cached_tokens: int = 0  # the part of input_tokens Gemini billed at its cheaper cached rate
    output_tokens: int = 0
    errors: int = 0
    seconds: float = 0.0
    urls_read: list[str] = field(default_factory=list)

    @property
    def tokens(self) -> int:
        return self.input_tokens + self.output_tokens

    def add_reply(self, reply: Reply) -> None:
        self.input_tokens += reply.input_tokens
        self.cached_tokens += reply.cached_tokens
        self.output_tokens += reply.output_tokens
        self.seconds += reply.replayed_seconds

    def add_page(self, page: Page) -> None:
        """Counts each page once, even if both steps read it."""
        if page.url not in self.urls_read:
            self.urls_read.append(page.url)
            self.pages_read += not page.error

    def absorb(self, other: "Trace") -> None:
        """Adds another row's work, when two rows turn out to be the same company."""
        self.searches += other.searches
        self.pages_read += other.pages_read
        self.input_tokens += other.input_tokens
        self.cached_tokens += other.cached_tokens
        self.output_tokens += other.output_tokens
        self.errors += other.errors
        self.seconds += other.seconds
        self.urls_read += [url for url in other.urls_read if url not in self.urls_read]


class RunLog:
    """One JSON object per line. Companies run concurrently, so every line names its company."""

    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("", encoding="utf-8")
        self.path = path

    def write(self, company_id: str, event: str, **data: Any) -> None:
        time = datetime.now().isoformat(timespec="seconds")
        line = {"time": time, "company": company_id, "event": event, **data}
        with self.path.open("a", encoding="utf-8") as file:
            file.write(json.dumps(line, ensure_ascii=False, default=str) + "\n")
