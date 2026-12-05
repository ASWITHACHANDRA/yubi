"""Deterministic bond cash-flow schedule generator."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import List

from src.daycount import add_months, adjust_business_day, is_end_of_month, year_fraction
from src.models import BondTermSheet, CashFlow, CouponFrequency


def _effective_coupon_rate(bond: BondTermSheet, accrual_start: date) -> Decimal:
    """Resolve coupon rate active at `accrual_start`, handling step-up/step-down schedules."""
    rate = bond.coupon_rate
    if not bond.step_coupons:
        return rate
    for eff_date, step_rate in sorted(bond.step_coupons, key=lambda x: x[0]):
        if eff_date <= accrual_start:
            rate = step_rate
        else:
            break
    return rate


def generate_schedule(bond: BondTermSheet) -> List[CashFlow]:
    """Generate the full deterministic cash-flow schedule from issue to maturity.

    Dates are built backward from maturity to preserve End-Of-Month (EOM) alignment
    and naturally handle short front stubs. Every dollar of `bond.face_value` is
    guaranteed to be repaid across the schedule.
    """
    if bond.frequency == CouponFrequency.ZERO:
        pay_date = adjust_business_day(
            bond.maturity_date, bond.business_day_rule, bond.holidays
        )
        dcf = year_fraction(bond.issue_date, bond.maturity_date, bond.day_count)
        return [
            CashFlow(
                accrual_start=bond.issue_date,
                accrual_end=bond.maturity_date,
                payment_date=pay_date,
                coupon_rate=Decimal("0"),
                coupon_amount=Decimal("0"),
                principal_amount=bond.face_value,
                remaining_principal_before=bond.face_value,
                year_fraction=dcf,
            )
        ]

    months_step = 12 // bond.frequency.value
    preserve_eom = bond.end_of_month and is_end_of_month(bond.maturity_date)

    # Backward date generation from maturity_date
    unadjusted_dates: List[date] = [bond.maturity_date]
    period_idx = 1
    while True:
        prev_date = add_months(
            bond.maturity_date, -period_idx * months_step, preserve_eom=preserve_eom
        )
        if prev_date <= bond.issue_date:
            break
        unadjusted_dates.append(prev_date)
        period_idx += 1

    unadjusted_dates.append(bond.issue_date)
    unadjusted_dates.reverse()

    schedule: List[CashFlow] = []
    remaining_principal = bond.face_value
    num_periods = len(unadjusted_dates) - 1

    for i in range(num_periods):
        accrual_start = unadjusted_dates[i]
        accrual_end = unadjusted_dates[i + 1]
        payment_date = adjust_business_day(
            accrual_end, bond.business_day_rule, bond.holidays
        )
        dcf = year_fraction(accrual_start, accrual_end, bond.day_count)
        eff_rate = _effective_coupon_rate(bond, accrual_start)
        coupon_amt = remaining_principal * eff_rate * dcf

        if i == num_periods - 1:
            principal_amt = remaining_principal
        else:
            frac = bond.amortization_fractions.get(
                accrual_end,
                bond.amortization_fractions.get(payment_date, Decimal("0")),
            )
            scheduled_amt = bond.face_value * frac
            principal_amt = min(scheduled_amt, remaining_principal)

        schedule.append(
            CashFlow(
                accrual_start=accrual_start,
                accrual_end=accrual_end,
                payment_date=payment_date,
                coupon_rate=eff_rate,
                coupon_amount=coupon_amt,
                principal_amount=principal_amt,
                remaining_principal_before=remaining_principal,
                year_fraction=dcf,
            )
        )
        remaining_principal -= principal_amt

    return schedule
