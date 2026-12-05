"""Unit, edge-case, and mathematical invariant tests for bond pricing & risk."""

import unittest
from datetime import date
from decimal import Decimal

from src.market_data import YieldCurve
from src.models import (
    BondTermSheet,
    BusinessDayConvention,
    CouponFrequency,
    DayCountConvention,
)
from src.pricing import price_bond_by_curve, price_bond_by_ytm, solve_ytm
from src.schedule import generate_schedule


class TestBondPricingInvariants(unittest.TestCase):
    def setUp(self) -> None:
        self.par_bond = BondTermSheet(
            bond_id="PAR-TEST",
            issue_date=date(2025, 1, 1),
            maturity_date=date(2030, 1, 1),
            face_value=Decimal("1000.00"),
            coupon_rate=Decimal("0.08"),
            frequency=CouponFrequency.SEMI_ANNUAL,
            day_count=DayCountConvention.THIRTY_360,
            business_day_rule=BusinessDayConvention.UNADJUSTED,
        )

    def test_par_bond_exact_pricing_invariant(self) -> None:
        # When coupon == ytm on issue date under exact 30/360 periodic schedule, Dirty == Clean == Face
        res = price_bond_by_ytm(
            self.par_bond, settlement_date=date(2025, 1, 1), ytm=Decimal("0.08")
        )
        self.assertEqual(res.accrued_interest, Decimal("0"))
        self.assertLess(abs(res.dirty_price - Decimal("1000.00")), Decimal("1e-9"))
        self.assertLess(abs(res.clean_price - Decimal("1000.00")), Decimal("1e-9"))

    def test_clean_plus_accrued_equals_dirty_invariant(self) -> None:
        # Mid-period settlement
        res = price_bond_by_ytm(
            self.par_bond, settlement_date=date(2025, 4, 1), ytm=Decimal("0.075")
        )
        self.assertGreater(res.accrued_interest, Decimal("0"))
        self.assertLess(abs((res.clean_price + res.accrued_interest) - res.dirty_price), Decimal("1e-12"))

    def test_price_yield_strict_monotonicity_and_convexity(self) -> None:
        settle = date(2025, 3, 15)
        yields = [Decimal("0.02"), Decimal("0.05"), Decimal("0.08"), Decimal("0.12"), Decimal("0.20")]
        prices = [price_bond_by_ytm(self.par_bond, settle, y).dirty_price for y in yields]
        for i in range(len(prices) - 1):
            self.assertGreater(prices[i], prices[i + 1])

        res = price_bond_by_ytm(self.par_bond, settle, Decimal("0.08"))
        self.assertGreater(res.convexity, Decimal("0"))
        # DV01 approximation parity: DV01 ~ ModDur * DirtyPrice * 1e-4
        approx_dv01 = res.modified_duration * res.dirty_price * Decimal("0.0001")
        self.assertLess(abs(res.dv01 - approx_dv01), Decimal("0.01"))

    def test_ytm_solver_roundtrip_extreme_yields(self) -> None:
        settle = date(2025, 4, 10)
        sched = generate_schedule(self.par_bond)
        remaining = [cf for cf in sched if cf.payment_date > settle]

        # Test negative, normal, and distressed high yields
        for true_ytm in (Decimal("-0.015"), Decimal("0.07325"), Decimal("0.45")):
            val = price_bond_by_ytm(self.par_bond, settle, true_ytm)
            solved = solve_ytm(self.par_bond, remaining, settle, val.dirty_price)
            self.assertLess(abs(solved - true_ytm), Decimal("1e-10"))

    def test_flat_annual_curve_parity_with_ytm_pricing(self) -> None:
        val_date = date(2025, 1, 1)
        flat_rate = Decimal("0.075")
        curve = YieldCurve(
            valuation_date=val_date,
            tenor_rates=[(Decimal("1.0"), flat_rate), (Decimal("5.0"), flat_rate)],
            day_count=DayCountConvention.THIRTY_360,
            compounding="ANNUAL",
        )
        curve_res = price_bond_by_curve(
            self.par_bond, curve, settlement_date=val_date, compounding_freq=1
        )
        ytm_res = price_bond_by_ytm(
            self.par_bond, settlement_date=val_date, ytm=flat_rate, compounding_freq=1
        )
        self.assertLess(abs(curve_res.dirty_price - ytm_res.dirty_price), Decimal("1e-9"))
        self.assertLess(abs(curve_res.ytm - flat_rate), Decimal("1e-9"))

    def test_matured_bond_raises(self) -> None:
        with self.assertRaises(ValueError):
            price_bond_by_ytm(
                self.par_bond, settlement_date=date(2030, 1, 1), ytm=Decimal("0.08")
            )


if __name__ == "__main__":
    unittest.main()
