"""Per-company counters for the Trace tab, and a JSONL log of every step of a run."""

import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any


@dataclass
class Trace:
    company_id: str
    searches: int = 0
    pages_read: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    errors: int = 0
    seconds: float = 0.0
    replayed_seconds: float = 0.0  # LLM time that a cache replay skipped, so replays report real time
    urls_read: list[str] = field(default_factory=list)

    @property
    def tokens(self) -> int:
        return self.input_tokens + self.output_tokens

    def add_url(self, url: str) -> None:
        if url not in self.urls_read:
            self.urls_read.append(url)

    def absorb(self, other: "Trace") -> None:
        """Adds another run's work, when two rows turn out to be the same company."""
        self.searches += other.searches
        self.pages_read += other.pages_read
        self.input_tokens += other.input_tokens
        self.output_tokens += other.output_tokens
        self.errors += other.errors
        self.seconds = round(self.seconds + other.seconds, 1)
        for url in other.urls_read:
            self.add_url(url)


class RunLog:
    """One JSON object per line. Companies run concurrently, so every line names its company."""

    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("", encoding="utf-8")
        self.path = path

    def write(self, company_id: str, event: str, **data: Any) -> None:
        line = {
            "time": datetime.now().isoformat(timespec="seconds"),
            "company": company_id,
            "event": event,
            **data,
        }
        with self.path.open("a", encoding="utf-8") as file:
            file.write(json.dumps(line, ensure_ascii=False, default=str) + "\n")
