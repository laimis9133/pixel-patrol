"""Time windows and the calendar arithmetic used to plan downloads and comparisons."""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

from dateutil.relativedelta import relativedelta

# How long the study windows of an analysis are.
Cadence = Literal["month", "half-month"]
CADENCES: tuple[Cadence, ...] = ("month", "half-month")


@dataclass(frozen=True)
class TimeWindow:
    """A closed date interval: both ``start`` and ``end`` are included."""

    start: date
    end: date

    def __post_init__(self) -> None:
        if self.start > self.end:
            raise ValueError(f"Window start {self.start} is after its end {self.end}")

    @property
    def openeo_extent(self) -> list[str]:
        """The window as an openEO ``temporal_extent``, whose end date is exclusive."""
        return [self.start.isoformat(), (self.end + timedelta(days=1)).isoformat()]

    @property
    def days(self) -> int:
        """Number of days in the window."""
        return (self.end - self.start).days + 1

    def contains(self, day: date) -> bool:
        """Whether ``day`` falls inside the window."""
        return self.start <= day <= self.end

    def covers(self, other: TimeWindow) -> bool:
        """Whether ``other`` lies completely inside this window."""
        return self.start <= other.start and other.end <= self.end

    def years_earlier(self, years: int) -> TimeWindow:
        """The same calendar window ``years`` years earlier."""
        shift = relativedelta(years=years)
        return TimeWindow(self.start - shift, self.end - shift)

    def previous_year(self) -> TimeWindow:
        """The same calendar window one year earlier (a seasonally matched baseline)."""
        return self.years_earlier(1)

    @property
    def is_month(self) -> bool:
        """Whether the window is exactly one calendar month."""
        return self == month_window(self.start)

    @property
    def key(self) -> str:
        """Short machine-readable name: ``2021-03`` for a month, else the first day."""
        return f"{self.start:%Y-%m}" if self.is_month else str(self.start)

    def label(self, short: bool = False) -> str:
        """Name for people: ``March 2021`` (``Mar 2021``), or ``1–15 Mar 2021``."""
        if self.is_month:
            return f"{self.start:%b %Y}" if short else f"{self.start:%B %Y}"
        if (self.start.year, self.start.month) == (self.end.year, self.end.month):
            return f"{self.start.day}–{self.end.day} {self.start:%b %Y}"
        return f"{self.start:%d %b %Y} – {self.end:%d %b %Y}"

    def __str__(self) -> str:
        return f"{self.start}..{self.end}"


def parse_date(text: str, *, period_end: bool = False) -> date:
    """Parse ``YYYY-MM-DD`` or ``YYYY-MM``.

    Args:
        text: The date. A month (``YYYY-MM``) means its first day, or its last day if
            ``period_end`` is true.
        period_end: Interpret a month as the end of a period.

    Raises:
        ValueError: If the text is not one of the two formats.
    """
    text = text.strip()
    parts = text.split("-")
    try:
        if len(parts) == 3:
            return date.fromisoformat(text)
        if len(parts) == 2:
            year, month = int(parts[0]), int(parts[1])
            day = calendar.monthrange(year, month)[1] if period_end else 1
            return date(year, month, day)
    except ValueError as error:
        raise ValueError(f"Invalid date {text!r}: {error}") from error
    raise ValueError(f"Invalid date {text!r}: use YYYY-MM-DD or YYYY-MM")


def month_window(day: date) -> TimeWindow:
    """The calendar month that contains ``day``."""
    last_day = calendar.monthrange(day.year, day.month)[1]
    return TimeWindow(day.replace(day=1), day.replace(day=last_day))


def month_windows(start: date, end: date) -> list[TimeWindow]:
    """Calendar months from the month of ``start`` up to and including the month of ``end``."""
    months = []
    first_day = start.replace(day=1)
    while first_day <= end:
        months.append(month_window(first_day))
        first_day += relativedelta(months=1)
    return months


def half_month_windows(start: date, end: date) -> list[TimeWindow]:
    """Half months (1st–15th, 16th–last day) from the one containing ``start`` to ``end``.

    Sentinel-1 revisits each orbit track every 6 or 12 days, so a half month holds one to
    three passes of every track: the shortest window in which change can still be measured
    against speckle.
    """
    windows = []
    for month in month_windows(start, end):
        first = TimeWindow(month.start, month.start.replace(day=15))
        second = TimeWindow(month.start.replace(day=16), month.end)
        windows += [w for w in (first, second) if w.end >= start and w.start <= end]
    return windows


def study_windows(start: date, end: date, cadence: Cadence = "month") -> list[TimeWindow]:
    """The study windows of an analysis: calendar months or half months."""
    if cadence == "half-month":
        return half_month_windows(start, end)
    if cadence == "month":
        return month_windows(start, end)
    raise ValueError(f"Unknown cadence {cadence!r} (use one of {', '.join(CADENCES)})")


def quarter_windows(start: date, end: date) -> list[TimeWindow]:
    """Calendar quarters from the quarter of ``start`` up to and including that of ``end``.

    Downloads are made one quarter at a time: small enough for a synchronous openEO
    request, and the cached files can be shared between runs with different months.
    """
    quarters = []
    first_month = 3 * ((start.month - 1) // 3) + 1
    first_day = date(start.year, first_month, 1)
    while first_day <= end:
        last_day = first_day + relativedelta(months=3) - timedelta(days=1)
        quarters.append(TimeWindow(first_day, last_day))
        first_day += relativedelta(months=3)
    return quarters
