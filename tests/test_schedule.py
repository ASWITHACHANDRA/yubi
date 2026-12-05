"""Tests for deterministic cash-flow schedule generation and invariants."""

import unittest
from datetime import date
from decimal import Decimal

from src.models import (
    BondTermSheet,
    BusinessDayConvention,
    CouponFrequency,
    DayCountConvention,
)
from src.schedule import generate_schedule


class TestCashFlowSchedule(unittest.TestCase):
    def test_bullet_semiannual_schedule_and_principal_invariant(self) -> None:
        bond = BondTermSheet(
            bond_id="BULLET-2Y",
            issue_date=date(2025, 1, 15),
            maturity_date=date(2027, 1, 15),
            face_value=Decimal("1000.00"),
            coupon_rate=Decimal("0.08"),
            frequency=CouponFrequency.SEMI_ANNUAL,
            day_count=DayCountConvention.THIRTY_360,
            business_day_rule=BusinessDayConvention.UNADJUSTED,
        )
        sched = generate_schedule(bond)
        self.assertEqual(len(sched), 4)
        for cf in sched:
            self.assertEqual(cf.coupon_amount, Decimal("40.00"))
        self.assertEqual(sum(cf.principal_amount for cf in sched), bond.face_value)

    def test_eom_preservation_across_february(self) -> None:
        bond = BondTermSheet(
            bond_id="EOM-TEST",
            issue_date=date(2024, 2, 29),
            maturity_date=date(2025, 8, 31),
            face_value=Decimal("1000.00"),
            coupon_rate=Decimal("0.06"),
            frequency=CouponFrequency.SEMI_ANNUAL,
            day_count=DayCountConvention.ACT_365,
            business_day_rule=BusinessDayConvention.UNADJUSTED,
            end_of_month=True,
        )
        sched = generate_schedule(bond)
        end_dates = [cf.accrual_end for cf in sched]
        self.assertEqual(
            end_dates,
            [date(2024, 8, 31), date(2025, 2, 28), date(2025, 8, 31)],
        )

    def test_short_front_stub(self) -> None:
        bond = BondTermSheet(
            bond_id="SHORT-STUB",
            issue_date=date(2025, 4, 15),
            maturity_date=date(2026, 6, 30),
            face_value=Decimal("1000.00"),
            coupon_rate=Decimal("0.06"),
            frequency=CouponFrequency.SEMI_ANNUAL,
            day_count=DayCountConvention.ACT_365,
            business_day_rule=BusinessDayConvention.UNADJUSTED,
        )
        sched = generate_schedule(bond)
        self.assertEqual(sched[0].accrual_start, date(2025, 4, 15))
        self.assertEqual(sched[0].accrual_end, date(2025, 6, 30))
        self.assertEqual(len(sched), 3)

    def test_step_up_and_amortizing_invariants(self) -> None:
        bond = BondTermSheet(
            bond_id="STEP-AMORT",
            issue_date=date(2025, 1, 1),
            maturity_date=date(2027, 1, 1),
            face_value=Decimal("1000.00"),
            coupon_rate=Decimal("0.06"),
            frequency=CouponFrequency.ANNUAL,
            day_count=DayCountConvention.THIRTY_360,
            business_day_rule=BusinessDayConvention.UNADJUSTED,
            step_coupons=((date(2026, 1, 1), Decimal("0.09")),),
            amortization_fractions={date(2026, 1, 1): Decimal("0.40")},
        )
        sched = generate_schedule(bond)
        self.assertEqual(len(sched), 2)
        # Year 1: 1000 * 6% = 60 coupon, 400 principal
        self.assertEqual(sched[0].coupon_amount, Decimal("60.00"))
        self.assertEqual(sched[0].principal_amount, Decimal("400.00"))
        # Year 2: 600 remaining * 9% = 54 coupon, 600 principal
        self.assertEqual(sched[1].coupon_amount, Decimal("54.00"))
        self.assertEqual(sched[1].principal_amount, Decimal("600.00"))
        self.assertEqual(sum(cf.principal_amount for cf in sched), bond.face_value)

    def test_zero_coupon_schedule(self) -> None:
        bond = BondTermSheet(
            bond_id="ZCB",
            issue_date=date(2025, 1, 1),
            maturity_date=date(2028, 1, 1),
            face_value=Decimal("1000.00"),
            coupon_rate=Decimal("0"),
            frequency=CouponFrequency.ZERO,
        )
        sched = generate_schedule(bond)
        self.assertEqual(len(sched), 1)
        self.assertEqual(sched[0].coupon_amount, Decimal("0"))
        self.assertEqual(sched[0].principal_amount, Decimal("1000.00"))


if __name__ == "__main__":
    unittest.main()
