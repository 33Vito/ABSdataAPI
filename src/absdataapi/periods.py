"""SDMX time-period arithmetic for monthly and quarterly frequencies."""

from __future__ import annotations

import calendar
import datetime as dt
import re

_PATTERNS = {
    "M": re.compile(r"^(\d{4})-(0[1-9]|1[0-2])$"),
    "Q": re.compile(r"^(\d{4})-Q([1-4])$"),
}
_PER_YEAR = {"M": 12, "Q": 4}


class PeriodError(ValueError):
    """A period string does not match its frequency."""


def validate_period(period: str, frequency: str) -> str:
    pattern = _PATTERNS.get(frequency)
    if pattern is None:
        raise PeriodError(f"unsupported frequency {frequency!r}")
    if not pattern.match(period):
        raise PeriodError(f"period {period!r} does not match frequency {frequency!r}")
    return period


def period_index(period: str, frequency: str) -> int:
    """Return a monotonic integer index for a period."""
    validate_period(period, frequency)
    match = _PATTERNS[frequency].match(period)
    assert match is not None
    year, sub = int(match.group(1)), int(match.group(2))
    return year * _PER_YEAR[frequency] + (sub - 1)


def period_from_index(index: int, frequency: str) -> str:
    year, sub = divmod(index, _PER_YEAR[frequency])
    if frequency == "M":
        return f"{year:04d}-{sub + 1:02d}"
    return f"{year:04d}-Q{sub + 1}"


def period_range(start: str, end: str, frequency: str) -> list[str]:
    lo, hi = period_index(start, frequency), period_index(end, frequency)
    return [period_from_index(i, frequency) for i in range(lo, hi + 1)]


def split_range(start: str, end: str, frequency: str) -> tuple[tuple[str, str], tuple[str, str]]:
    """Split an inclusive range into two halves. The range must hold two or more periods."""
    lo, hi = period_index(start, frequency), period_index(end, frequency)
    if hi <= lo:
        raise PeriodError("cannot split a single-period range")
    mid = (lo + hi) // 2
    return (
        (period_from_index(lo, frequency), period_from_index(mid, frequency)),
        (period_from_index(mid + 1, frequency), period_from_index(hi, frequency)),
    )


def period_end_date(period: str, frequency: str) -> dt.date:
    """Last calendar day of a monthly or quarterly period."""
    idx = period_index(period, frequency)
    year, sub = divmod(idx, _PER_YEAR[frequency])
    last_month = sub + 1 if frequency == "M" else (sub + 1) * 3
    return dt.date(year, last_month, calendar.monthrange(year, last_month)[1])
