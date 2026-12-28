"""Settings, read from the environment and `.env`. Every tunable number lives here."""

from datetime import date
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]

# USD per 1M tokens (input, output incl. thinking), Gemini standard tier, as of December 2026.
# Google doubles the 3.8 Flash price from 1 January 2027 (to 1.50, 7.50): update this table then.
PRICES = {
    "gemini-3.5-flash-lite": (0.30, 2.50),
    "gemini-3.8-flash": (0.75, 3.75),
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    gemini_api_key: str = ""
    tavily_api_key: str = ""
    model: str = "gemini-3.8-flash"
    # None keeps the model default. Google advises against low temperatures on Gemini 3 models
    # (they can loop); reproducibility comes from the LLM cache instead.
    temperature: float | None = None

    # Pinned so every run is reproducible; override with --run-date.
    run_date: date = date(2026, 12, 10)

    # Companies researched at the same time. Retries absorb occasional rate limits; lower it if they persist.
    max_concurrent_companies: int = 5
    max_searches: int = 14
    # v2 fix: identity research may use at most this many of the searches (2 of them run by code), so
    # it can never starve the signal research. In v1, Mercury spent 10 of 14 on identity.
    max_identity_searches: int = 6
    max_pages: int = 12
    max_turns_per_phase: int = 15
    max_tokens: int = 400_000
    max_seconds_per_company: int = 300
    page_chunk_chars: int = 8_000
    search_results: int = 5

    data_dir: Path = ROOT / "data"
    cache_dir: Path = ROOT / "cache"
    runs_dir: Path = ROOT / "runs"
    labels_path: Path = ROOT / "eval" / "my_labels.csv"
    results_path: Path = ROOT.parent / "results.xlsx"  # the deliverable, next to code/

    @field_validator("model")
    @classmethod
    def model_has_a_price(cls, model: str) -> str:
        """Checked at start, so a missing price fails before any money is spent, not at the end."""
        if model not in PRICES:
            raise ValueError(f"no price for model {model!r}: add it to PRICES in config.py")
        return model

    @property
    def window_start(self) -> date:
        """The day 12 months before the run date (signals must happen on or after it)."""
        return one_year_before(self.run_date)

    def cost_usd(self, input_tokens: int, output_tokens: int) -> float:
        input_price, output_price = PRICES[self.model]
        return (input_tokens * input_price + output_tokens * output_price) / 1_000_000


def one_year_before(day: date) -> date:
    try:
        return day.replace(year=day.year - 1)
    except ValueError:  # 29 February
        return day.replace(year=day.year - 1, day=28)
