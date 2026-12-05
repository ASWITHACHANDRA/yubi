"""Unit, invariant, and clearing-convergence tests for Price Elasticity of Demand."""

import unittest
from datetime import date
from decimal import Decimal

from src.elasticity import (
    IsoelasticDemandModel,
    LogitYieldDemandModel,
    analyze_bond_elasticity,
    arc_price_elasticity,
)
from src.models import BondTermSheet, BusinessDayConvention, CouponFrequency, DayCountConvention
from src.pricing import price_bond_by_ytm


class TestPriceElasticityOfDemand(unittest.TestCase):
    def setUp(self) -> None:
        self.bond = BondTermSheet(
            bond_id="ELAST-BOND",
            issue_date=date(2025, 1, 1),
            maturity_date=date(2030, 1, 1),
            face_value=Decimal("1000.00"),
            coupon_rate=Decimal("0.075"),
            frequency=CouponFrequency.SEMI_ANNUAL,
            day_count=DayCountConvention.ACT_365,
            business_day_rule=BusinessDayConvention.UNADJUSTED,
        )
        self.settle = date(2026, 6, 1)

    def test_isoelastic_model_recovers_exact_elasticity(self) -> None:
        ref_ytm = Decimal("0.075")
        ref_val = price_bond_by_ytm(self.bond, self.settle, ref_ytm)
        target_elasticity = Decimal("-1.75")
        model = IsoelasticDemandModel(
            base_price=ref_val.dirty_price,
            base_demand=Decimal("1000000"),
            elasticity=target_elasticity,
        )
        res = analyze_bond_elasticity(self.bond, self.settle, ref_ytm, model)
        self.assertLess(abs(res.point_price_elasticity - target_elasticity), Decimal("1e-3"))
        self.assertGreater(res.yield_semi_elasticity, Decimal("0"))

    def test_logit_order_book_clearing_convergence(self) -> None:
        ref_ytm = Decimal("0.08")
        model = LogitYieldDemandModel(
            max_demand=Decimal("500000000"),
            mid_yield=Decimal("0.08"),
            steepness=Decimal("200"),
        )
        target_supply = Decimal("325000000")
        res = analyze_bond_elasticity(
            self.bond, self.settle, ref_ytm, model, target_supply=target_supply
        )
        self.assertIsNotNone(res.clearing_price)
        self.assertIsNotNone(res.clearing_yield)
        self.assertLess(res.point_price_elasticity, Decimal("0"))

        clearing_demand = model.demand(res.clearing_price, res.clearing_yield)
        rel_err = abs(clearing_demand - target_supply) / target_supply
        self.assertLess(rel_err, Decimal("1e-6"))

    def test_arc_elasticity_sign_and_value(self) -> None:
        ed = arc_price_elasticity(
            Decimal("100"), Decimal("1000"), Decimal("110"), Decimal("800")
        )
        self.assertLess(ed, Decimal("0"))
        # %dQ = -200/900 = -2/9; %dP = 10/105 = 2/21 => Ed = -21/9 = -7/3
        self.assertLess(abs(ed - Decimal("-7") / Decimal("3")), Decimal("1e-10"))

    def test_unachievable_supply_raises_error(self) -> None:
        model = LogitYieldDemandModel(
            max_demand=Decimal("100000"),
            mid_yield=Decimal("0.08"),
            steepness=Decimal("150"),
        )
        with self.assertRaises(ValueError):
            analyze_bond_elasticity(
                self.bond,
                self.settle,
                Decimal("0.08"),
                model,
                target_supply=Decimal("150000"),
            )


if __name__ == "__main__":
    unittest.main()
