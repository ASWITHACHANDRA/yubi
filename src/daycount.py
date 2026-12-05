"""Exact day-count fraction and business-day calendar adjustment utilities."""

from __future__ import annotations

import calendar
from datetime import date, timedelta
from decimal import Decimal
from typing import FrozenSet

from src.models import BusinessDayConvention, DayCountConvention


def is_leap_year(year: int) -> bool:
    """Return True if `year` is a Gregorian leap year."""
    return calendar.isleap(year)


def is_end_of_month(d: date) -> bool:
    """Return True if `d` is the last calendar day of its month."""
    return d.day == calendar.monthrange(d.year, d.month)[1]


def add_months(d: date, months: int, preserve_eom: bool = True) -> date:
    """Shift a date by `months` (positive or negative), clamping to month-end."""
    total_months = (d.year * 12 + (d.month - 1)) + months
    target_year = total_months // 12
    target_month = (total_months % 12) + 1
    last_day = calendar.monthrange(target_year, target_month)[1]
    if preserve_eom and is_end_of_month(d):
        target_day = last_day
    else:
        target_day = min(d.day, last_day)
    return date(target_year, target_month, target_day)


def is_business_day(d: date, holidays: FrozenSet[date] = frozenset()) -> bool:
    """Return True if `d` is Monday-Friday and not in `holidays`."""
    return d.weekday() < 5 and d not in holidays


def adjust_business_day(
    d: date,
    convention: BusinessDayConvention,
    holidays: FrozenSet[date] = frozenset(),
) -> date:
    """Adjust a date according to standard ISDA business-day conventions."""
    if convention == BusinessDayConvention.UNADJUSTED or is_business_day(d, holidays):
        return d

    if convention == BusinessDayConvention.FOLLOWING:
        cur = d
        while not is_business_day(cur, holidays):
            cur += timedelta(days=1)
        return cur

    if convention == BusinessDayConvention.PRECEDING:
        cur = d
        while not is_business_day(cur, holidays):
            cur -= timedelta(days=1)
        return cur

    if convention == BusinessDayConvention.MODIFIED_FOLLOWING:
        cur = d
        while not is_business_day(cur, holidays):
            cur += timedelta(days=1)
        if cur.month != d.month:
            cur = d
            while not is_business_day(cur, holidays):
                cur -= timedelta(days=1)
        return cur

    raise ValueError(f"Unsupported business day convention: {convention}")


def add_business_days(
    d: date,
    days: int,
    holidays: FrozenSet[date] = frozenset(),
) -> date:
    """Advance `d` by `days` business days (used for T+N settlement)."""
    if days < 0:
        raise ValueError("days must be non-negative")
    cur = d
    remaining = days
    while remaining > 0:
        cur += timedelta(days=1)
        if is_business_day(cur, holidays):
            remaining -= 1
    return cur


def _act_act_isda(start: date, end: date) -> Decimal:
    """Compute ACT/ACT (ISDA) year fraction split accurately across leap/non-leap years."""
    if start.year == end.year:
        basis = Decimal("366") if is_leap_year(start.year) else Decimal("365")
        return Decimal((end - start).days) / basis

    # First partial year: [start, Jan 1 of start.year + 1)
    first_year_end = date(start.year + 1, 1, 1)
    first_basis = Decimal("366") if is_leap_year(start.year) else Decimal("365")
    fraction = Decimal((first_year_end - start).days) / first_basis

    # Full intermediate years each contribute exactly 1.0 year
    intermediate_years = end.year - start.year - 1
    if intermediate_years > 0:
        fraction += Decimal(intermediate_years)

    # Final partial year: [Jan 1 of end.year, end)
    last_year_start = date(end.year, 1, 1)
    last_basis = Decimal("366") if is_leap_year(end.year) else Decimal("365")
    fraction += Decimal((end - last_year_start).days) / last_basis
    return fraction


def year_fraction(
    start: date,
    end: date,
    convention: DayCountConvention,
) -> Decimal:
    """Calculate exact Decimal year fraction between `start` and `end`.

    Raises ValueError if `end < start`. Returns Decimal("0") if `end == start`.
    """
    if end < start:
        raise ValueError(f"end date ({end}) cannot precede start date ({start})")
    if end == start:
        return Decimal("0")

    actual_days = Decimal((end - start).days)

    if convention == DayCountConvention.ACT_365:
        return actual_days / Decimal("365")

    if convention == DayCountConvention.ACT_360:
        return actual_days / Decimal("360")

    if convention == DayCountConvention.ACT_ACT:
        return _act_act_isda(start, end)

    if convention == DayCountConvention.THIRTY_360:
        d1 = min(start.day, 30)
        d2 = 30 if (end.day == 31 and d1 == 30) else end.day
        days_360 = 360 * (end.year - start.year) + 30 * (end.month - start.month) + (d2 - d1)
        return Decimal(days_360) / Decimal("360")

    if convention == DayCountConvention.THIRTY_E_360:
        d1 = min(start.day, 30)
        d2 = min(end.day, 30)
        days_360 = 360 * (end.year - start.year) + 30 * (end.month - start.month) + (d2 - d1)
        return Decimal(days_360) / Decimal("360")

    raise ValueError(f"Unsupported day-count convention: {convention}")
