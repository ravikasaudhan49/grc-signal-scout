from datetime import date

import pytest
from pydantic import ValidationError

from signal_scout.config import Settings, one_year_before


def test_unknown_model_fails_before_anything_runs():
    with pytest.raises(ValidationError, match="no price"):
        Settings(model="some-unpriced-model")


def test_window_is_twelve_months():
    assert one_year_before(date(2026, 12, 10)) == date(2025, 12, 10)


def test_window_from_leap_day():
    assert one_year_before(date(2028, 2, 29)) == date(2027, 2, 28)
