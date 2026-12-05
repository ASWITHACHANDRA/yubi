"""Core domain models, enums, and strict validation for the Bond Pricing Engine."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from enum import Enum
from typing import Dict, FrozenSet, List, Optional, Tuple


class DayCountConvention(str, Enum):
    """Supported industry day-count fraction conventions."""

    ACT_ACT = "ACT/ACT"
    ACT_365 = "ACT/365"
    ACT_360 = "ACT/360"
    THIRTY_360 = "30/360"
    THIRTY_E_360 = "30E/360"


class BusinessDayConvention(str, Enum):
    """Business day adjustment rules for coupon and maturity dates."""

    UNADJUSTED = "UNADJUSTED"
    FOLLOWING = "FOLLOWING"
    MODIFIED_FOLLOWING = "MODIFIED_FOLLOWING"
    PRECEDING = "PRECEDING"


class CouponFrequency(int, Enum):
    """Annual coupon payment frequency."""

    ZERO = 0
    ANNUAL = 1
    SEMI_ANNUAL = 2
    QUARTERLY = 4
    MONTHLY = 12


@dataclass(frozen=True)
class BondTermSheet:
    """Immutable specification of a fixed-income bond term sheet.

    Supports fixed-rate bullet bonds, zero-coupon bonds, step-up/step-down
    coupons (via `step_coupons`), and amortizing bonds (via `amortization_schedule`).
    """

    bond_id: str
    issue_date: date
    maturity_date: date
    face_value: Decimal
    coupon_rate: Decimal  # Annualized decimal rate, e.g. Decimal("0.075") for 7.5%
    frequency: CouponFrequency = CouponFrequency.SEMI_ANNUAL
    day_count: DayCountConvention = DayCountConvention.ACT_365
    business_day_rule: BusinessDayConvention = BusinessDayConvention.MODIFIED_FOLLOWING
    end_of_month: bool = True
    settlement_days: int = 1
    # Optional step-up/step-down coupon overrides: sorted list of (effective_date, new_annual_rate)
    step_coupons: Tuple[Tuple[date, Decimal], ...] = ()
    # Optional amortization schedule: mapping payment index (1-based) or date ISO -> principal fraction repaid
    # Remaining principal fractions must sum to <= 1; any remainder is repaid at maturity.
    amortization_fractions: Dict[date, Decimal] = field(default_factory=dict)
    holidays: FrozenSet[date] = field(default_factory=frozenset)

    def __post_init__(self) -> None:
        if not self.bond_id or not self.bond_id.strip():
            raise ValueError("bond_id must be a non-empty string")
        if self.maturity_date <= self.issue_date:
            raise ValueError(
                f"maturity_date ({self.maturity_date}) must be strictly after issue_date ({self.issue_date})"
            )
        if self.face_value <= Decimal("0"):
            raise ValueError(f"face_value must be positive, got {self.face_value}")
        if self.coupon_rate < Decimal("0"):
            raise ValueError(f"coupon_rate cannot be negative, got {self.coupon_rate}")
        if self.frequency == CouponFrequency.ZERO and self.coupon_rate != Decimal("0"):
            raise ValueError("Zero-coupon bond must have coupon_rate == 0")
        if self.settlement_days < 0:
            raise ValueError(f"settlement_days cannot be negative, got {self.settlement_days}")
        for eff_date, rate in self.step_coupons:
            if eff_date < self.issue_date or eff_date > self.maturity_date:
                raise ValueError(f"step_coupon date {eff_date} outside [issue_date, maturity_date]")
            if rate < Decimal("0"):
                raise ValueError(f"step_coupon rate cannot be negative, got {rate}")
        if self.amortization_fractions:
            total_amort = sum(self.amortization_fractions.values(), Decimal("0"))
            if total_amort < Decimal("0") or total_amort > Decimal("1"):
                raise ValueError(
                    f"amortization_fractions sum must be in [0, 1], got {total_amort}"
                )
            for dt, frac in self.amortization_fractions.items():
                if frac < Decimal("0"):
                    raise ValueError(f"amortization fraction cannot be negative at {dt}")


@dataclass(frozen=True)
class CashFlow:
    """Single scheduled cash flow event for a bond."""

    accrual_start: date
    accrual_end: date
    payment_date: date
    coupon_rate: Decimal
    coupon_amount: Decimal
    principal_amount: Decimal
    remaining_principal_before: Decimal
    year_fraction: Decimal

    @property
    def total_amount(self) -> Decimal:
        return self.coupon_amount + self.principal_amount


@dataclass(frozen=True)
class BondValuationResult:
    """Deterministic valuation and risk analytics output for a single bond."""

    bond_id: str
    settlement_date: date
    dirty_price: Decimal
    clean_price: Decimal
    accrued_interest: Decimal
    ytm: Decimal
    macaulay_duration: Decimal
    modified_duration: Decimal
    dv01: Decimal
    convexity: Decimal
    remaining_cash_flows: List[CashFlow]
    pricing_mode: str  # "YTM" or "CURVE"


@dataclass(frozen=True)
class ElasticityResult:
    """Price elasticity of demand analytics and order-book clearing metrics."""

    reference_price: Decimal
    reference_yield: Decimal
    reference_demand: Decimal
    point_price_elasticity: Decimal
    yield_semi_elasticity: Decimal
    clearing_price: Optional[Decimal] = None
    clearing_yield: Optional[Decimal] = None
    target_supply: Optional[Decimal] = None
