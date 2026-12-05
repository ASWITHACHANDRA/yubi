"""Unit, edge-case, and invariant tests for day-count and business-day conventions."""

import unittest
from datetime import date
from decimal import Decimal

from src.daycount import add_business_days, adjust_business_day, year_fraction
from src.models import BusinessDayConvention, DayCountConvention


class TestDayCountAndCalendar(unittest.TestCase):
    def test_act_365_and_act_360(self) -> None:
        start = date(2025, 1, 1)
        end = date(2025, 7, 2)  # 182 days
        self.assertEqual(
            year_fraction(start, end, DayCountConvention.ACT_365),
            Decimal("182") / Decimal("365"),
        )
        self.assertEqual(
            year_fraction(start, end, DayCountConvention.ACT_360),
            Decimal("182") / Decimal("360"),
        )

    def test_act_act_isda_leap_year_split(self) -> None:
        # 2024 is leap (366 days), 2025 is non-leap (365 days)
        start = date(2024, 7, 1)
        end = date(2025, 7, 1)
        # Days in 2024 from Jul 1 to Jan 1 2025: 31+31+30+31+30+31 = 184
        # Days in 2025 from Jan 1 to Jul 1: 31+28+31+30+31+30 = 181
        expected = Decimal("184") / Decimal("366") + Decimal("181") / Decimal("365")
        self.assertEqual(year_fraction(start, end, DayCountConvention.ACT_ACT), expected)

    def test_thirty_360_and_thirty_e_360_edge_cases(self) -> None:
        # 30/360 adjusts d2=31 -> 30 only if d1 >= 30
        self.assertEqual(
            year_fraction(date(2025, 1, 31), date(2025, 3, 31), DayCountConvention.THIRTY_360),
            Decimal("60") / Decimal("360"),
        )
        self.assertEqual(
            year_fraction(date(2025, 1, 15), date(2025, 3, 31), DayCountConvention.THIRTY_360),
            Decimal("76") / Decimal("360"),
        )
        # 30E/360 clamps both d1 and d2 independently to 30
        self.assertEqual(
            year_fraction(date(2025, 1, 15), date(2025, 3, 31), DayCountConvention.THIRTY_E_360),
            Decimal("75") / Decimal("360"),
        )

    def test_additivity_invariant_for_actual_conventions(self) -> None:
        d1 = date(2023, 11, 15)
        d2 = date(2024, 2, 29)  # leap day
        d3 = date(2025, 4, 10)
        for conv in (
            DayCountConvention.ACT_ACT,
            DayCountConvention.ACT_365,
            DayCountConvention.ACT_360,
        ):
            lhs = year_fraction(d1, d3, conv)
            rhs = year_fraction(d1, d2, conv) + year_fraction(d2, d3, conv)
            self.assertLess(abs(lhs - rhs), Decimal("1e-25"))

    def test_modified_following_month_boundary_roll(self) -> None:
        # 2026-05-31 is Sunday; Following is Jun 1 (next month), so Modified Following rolls back to Fri May 29
        sunday_month_end = date(2026, 5, 31)
        self.assertEqual(
            adjust_business_day(sunday_month_end, BusinessDayConvention.FOLLOWING),
            date(2026, 6, 1),
        )
        self.assertEqual(
            adjust_business_day(sunday_month_end, BusinessDayConvention.MODIFIED_FOLLOWING),
            date(2026, 5, 29),
        )

    def test_holiday_skip_in_settlement_days(self) -> None:
        friday = date(2026, 12, 4)
        holidays = frozenset({date(2026, 12, 7)})  # Monday holiday
        self.assertEqual(add_business_days(friday, 1, holidays), date(2026, 12, 8))

    def test_reversed_dates_raise(self) -> None:
        with self.assertRaises(ValueError):
            year_fraction(date(2026, 5, 2), date(2026, 5, 1), DayCountConvention.ACT_365)


if __name__ == "__main__":
    unittest.main()
