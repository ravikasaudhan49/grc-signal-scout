"""Settings, read from the environment and `.env`. Every tunable number lives here."""

from datetime import date
from pathlib import Path
from typing import Literal, NamedTuple

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

Thinking = Literal["low", "medium", "high"]
ROOT = Path(__file__).resolve().parents[2]  # the project folder, above backend/


class Price(NamedTuple):
    """USD per 1M tokens. `cached` is for input Gemini has just seen at the start of an earlier call;
    `output` includes thinking."""

    input: float
    cached: float
    output: float


# Gemini standard tier, as of January 2027.
PRICES = {
    "gemini-3.5-flash-lite": Price(0.30, 0.03, 2.50),
    "gemini-3.8-flash": Price(1.50, 0.15, 7.50),
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    gemini_api_key: str = ""
    tavily_api_key: str = ""
    model: str = "gemini-3.8-flash"
    # How long the model thinks. Identity is mostly looking things up; judging events and their dates is
    # not, and with "low" it dated old events by the article that retold them.
    thinking_identity: Thinking = "low"
    thinking_signals: Thinking = "medium"

    run_date: date = Field(default_factory=date.today)  # events count if they are less than a year old

    # Limits per company. Searches include the ones code runs (2 in step 1, 3 in step 2).
    max_searches: int = 10
    max_pages: int = 10
    # Step 1 may use at most this many of each, so identity can never starve the signal research, even
    # when two rows turn out to be one company and both ran step 1.
    max_identity_share: int = 3
    max_turns_per_step: int = 12
    max_tokens: int = 250_000
    max_seconds_per_step: int = 180
    max_concurrent_companies: int = 8

    max_companies_per_run: int = 50
    estimated_usd_per_company: float = 0.09  # measured over full runs; shown before a run starts

    search_results: int = 5
    page_chars: int = 5_000  # a longer page is cut to its most relevant parts

    cache_dir: Path = ROOT / "cache"
    cache_days: int = 7  # older searches and pages are fetched again
    runs_dir: Path = ROOT / "runs"

    @field_validator("model")
    @classmethod
    def model_has_a_price(cls, model: str) -> str:
        """Checked at start, so a missing price fails before any money is spent, not at the end."""
        if model not in PRICES:
            raise ValueError(f"no price for model {model!r}: add it to PRICES in config.py")
        return model

    @property
    def missing_keys(self) -> list[str]:
        keys = {"GEMINI_API_KEY": self.gemini_api_key, "TAVILY_API_KEY": self.tavily_api_key}
        return [name for name, value in keys.items() if not value]

    @property
    def window_start(self) -> date:
        """The day 12 months before the run date (signals must happen on or after it)."""
        return one_year_before(self.run_date)

    def cost_usd(self, input_tokens: int, cached_tokens: int, output_tokens: int) -> float:
        """`cached_tokens` is the part of `input_tokens` billed at the cached rate."""
        price = PRICES[self.model]
        fresh_tokens = input_tokens - cached_tokens
        total = fresh_tokens * price.input + cached_tokens * price.cached + output_tokens * price.output
        return total / 1_000_000


def one_year_before(day: date) -> date:
    try:
        return day.replace(year=day.year - 1)
    except ValueError:  # 29 February
        return day.replace(year=day.year - 1, day=28)
