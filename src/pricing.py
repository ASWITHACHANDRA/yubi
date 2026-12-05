"""High-precision deterministic bond pricing, YTM solver, and risk analytics."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import List, Optional, Tuple

from src.daycount import add_business_days, year_fraction
from src.market_data import YieldCurve
from src.models import BondTermSheet, BondValuationResult, CashFlow, CouponFrequency
from src.schedule import generate_schedule

ONE = Decimal("1")
ZERO = Decimal("0")
BP = Decimal("0.0001")


def resolve_settlement_date(
    bond: BondTermSheet,
    valuation_date: date,
    settlement_date: Optional[date] = None,
) -> date:
    """Resolve settlement date either explicitly or via T+N business days."""
    if settlement_date is not None:
        return settlement_date
    return add_business_days(valuation_date, bond.settlement_days, bond.holidays)


def compute_accrued_interest(
    bond: BondTermSheet,
    schedule: List[CashFlow],
    settlement_date: date,
) -> Decimal:
    """Compute exact accrued interest as of `settlement_date`.

    For zero-coupon bonds or settlement on/before issue date, accrued interest is 0.
    If a payment date was holiday-adjusted past accrual_end, accrual caps at accrual_end.
    """
    if bond.frequency == CouponFrequency.ZERO or settlement_date <= bond.issue_date:
        return ZERO

    for cf in schedule:
        if cf.payment_date > settlement_date:
            if settlement_date <= cf.accrual_start:
                return ZERO
            accrual_cutoff = min(settlement_date, cf.accrual_end)
            dcf_accrued = year_fraction(cf.accrual_start, accrual_cutoff, bond.day_count)
            return cf.remaining_principal_before * cf.coupon_rate * dcf_accrued

    return ZERO


def _remaining_cash_flows(schedule: List[CashFlow], settlement_date: date) -> List[CashFlow]:
    """Return cash flows strictly after `settlement_date`."""
    remaining = [cf for cf in schedule if cf.payment_date > settlement_date]
    if not remaining:
        raise ValueError(
            f"Bond has no remaining cash flows after settlement_date {settlement_date}"
        )
    return remaining


def _ytm_compounding_freq(bond: BondTermSheet, override_freq: Optional[int] = None) -> int:
    if override_freq is not None:
        if override_freq <= 0:
            raise ValueError(f"compounding frequency must be positive, got {override_freq}")
        return override_freq
    return bond.frequency.value if bond.frequency.value > 0 else 2


def _precompute_cf_times(
    remaining_cfs: List[CashFlow],
    settlement_date: date,
    day_count,
) -> List[Tuple[Decimal, Decimal]]:
    """Precompute (year_fraction, total_cash_flow) pairs once per valuation."""
    return [
        (year_fraction(settlement_date, cf.payment_date, day_count), cf.total_amount)
        for cf in remaining_cfs
    ]


def _pv_and_derivatives_from_ytm(
    cf_times: List[Tuple[Decimal, Decimal]],
    ytm: Decimal,
    compounding_freq: int,
) -> Tuple[Decimal, Decimal, Decimal, Decimal]:
    """Compute (dirty_price, dP/dy, weighted_time_sum, convexity_sum) for a given YTM."""
    m = Decimal(compounding_freq)
    rate_per_period = ytm / m
    one_plus_r = ONE + rate_per_period
    if one_plus_r <= ZERO:
        raise ValueError(f"YTM ({ytm}) violates 1 + y/m > 0 for compounding_freq={compounding_freq}")

    ln_one_plus_r = one_plus_r.ln()
    dirty_price = ZERO
    dp_dy = ZERO
    weighted_time = ZERO
    convexity_num = ZERO
    inv_m = ONE / m

    for t, amount in cf_times:
        df = (-m * t * ln_one_plus_r).exp()
        pv = amount * df
        dirty_price += pv
        weighted_time += t * pv
        dp_dy -= t * pv / one_plus_r
        convexity_num += t * (t + inv_m) * pv

    return dirty_price, dp_dy, weighted_time, convexity_num


def solve_ytm(
    bond: BondTermSheet,
    remaining_cfs: List[CashFlow],
    settlement_date: date,
    target_dirty_price: Decimal,
    compounding_freq: Optional[int] = None,
    initial_guess: Decimal = Decimal("0.06"),
    tol: Decimal = Decimal("1e-12"),
    max_iter: int = 100,
    cf_times: Optional[List[Tuple[Decimal, Decimal]]] = None,
) -> Decimal:
    """Solve YTM from `target_dirty_price` using bracket-safeguarded Newton-Raphson.

    Combines quadratic Newton convergence with guaranteed bisection fallback inside
    a dynamically verified monotonic bracket.
    """
    if target_dirty_price <= ZERO:
        raise ValueError(f"target_dirty_price must be positive, got {target_dirty_price}")

    m_int = _ytm_compounding_freq(bond, compounding_freq)
    m = Decimal(m_int)
    times = cf_times if cf_times is not None else _precompute_cf_times(
        remaining_cfs, settlement_date, bond.day_count
    )

    low = -m * Decimal("0.95")
    high = Decimal("2.0")

    def f(y: Decimal) -> Decimal:
        pv, _, _, _ = _pv_and_derivatives_from_ytm(times, y, m_int)
        return pv - target_dirty_price

    # Expand upper bound if price is ultra-low (extremely high yield)
    while f(high) > ZERO and high < Decimal("50.0"):
        high *= Decimal("2")

    f_low = f(low)
    f_high = f(high)
    if f_low * f_high > ZERO:
        raise ValueError(
            f"Unable to bracket YTM for target_dirty_price={target_dirty_price} "
            f"within [{low}, {high}]"
        )

    y = min(max(initial_guess, low + Decimal("1e-6")), high - Decimal("1e-6"))

    for _ in range(max_iter):
        pv, dp_dy, _, _ = _pv_and_derivatives_from_ytm(times, y, m_int)
        err = pv - target_dirty_price
        if abs(err) <= tol:
            return y

        if err > ZERO:
            low = y
        else:
            high = y

        # Safeguarded Newton step
        if dp_dy != ZERO:
            newton_y = y - err / dp_dy
            if low < newton_y < high:
                y = newton_y
                continue

        # Fallback to bisection midpoint
        y = (low + high) / Decimal("2")

    return (low + high) / Decimal("2")


def _compute_risk_metrics(
    cf_times: List[Tuple[Decimal, Decimal]],
    ytm: Decimal,
    compounding_freq: int,
    dirty_price: Decimal,
    weighted_time: Decimal,
    convexity_num: Decimal,
) -> Tuple[Decimal, Decimal, Decimal, Decimal]:
    """Compute (macaulay_duration, modified_duration, dv01, convexity)."""
    m = Decimal(compounding_freq)
    one_plus_r = ONE + ytm / m
    macaulay_duration = weighted_time / dirty_price
    modified_duration = macaulay_duration / one_plus_r
    convexity = convexity_num / (dirty_price * one_plus_r * one_plus_r)

    pv_down, _, _, _ = _pv_and_derivatives_from_ytm(cf_times, ytm - BP, compounding_freq)
    pv_up, _, _, _ = _pv_and_derivatives_from_ytm(cf_times, ytm + BP, compounding_freq)
    dv01 = (pv_down - pv_up) / Decimal("2")
    return macaulay_duration, modified_duration, dv01, convexity


def price_bond_by_ytm(
    bond: BondTermSheet,
    settlement_date: date,
    ytm: Decimal,
    compounding_freq: Optional[int] = None,
) -> BondValuationResult:
    """Price a bond deterministically from a given Yield-to-Maturity (YTM)."""
    schedule = generate_schedule(bond)
    remaining = _remaining_cash_flows(schedule, settlement_date)
    accrued = compute_accrued_interest(bond, schedule, settlement_date)
    m_int = _ytm_compounding_freq(bond, compounding_freq)
    cf_times = _precompute_cf_times(remaining, settlement_date, bond.day_count)

    dirty_price, _, weighted_time, convexity_num = _pv_and_derivatives_from_ytm(
        cf_times, ytm, m_int
    )
    clean_price = dirty_price - accrued
    mac_dur, mod_dur, dv01, conv = _compute_risk_metrics(
        cf_times, ytm, m_int, dirty_price, weighted_time, convexity_num
    )

    return BondValuationResult(
        bond_id=bond.bond_id,
        settlement_date=settlement_date,
        dirty_price=dirty_price,
        clean_price=clean_price,
        accrued_interest=accrued,
        ytm=ytm,
        macaulay_duration=mac_dur,
        modified_duration=mod_dur,
        dv01=dv01,
        convexity=conv,
        remaining_cash_flows=remaining,
        pricing_mode="YTM",
    )


def price_bond_by_curve(
    bond: BondTermSheet,
    curve: YieldCurve,
    settlement_date: Optional[date] = None,
    credit_spread: Decimal = ZERO,
    compounding_freq: Optional[int] = None,
) -> BondValuationResult:
    """Price a bond deterministically against a zero-coupon `YieldCurve` + credit spread."""
    settle = resolve_settlement_date(bond, curve.valuation_date, settlement_date)
    schedule = generate_schedule(bond)
    remaining = _remaining_cash_flows(schedule, settle)
    accrued = compute_accrued_interest(bond, schedule, settle)

    df_settle = curve.discount_factor(settle, spread=credit_spread)
    dirty_price = ZERO
    for cf in remaining:
        df_cf = curve.discount_factor(cf.payment_date, spread=credit_spread)
        forward_df = df_cf / df_settle
        dirty_price += cf.total_amount * forward_df

    clean_price = dirty_price - accrued
    m_int = _ytm_compounding_freq(bond, compounding_freq)
    cf_times = _precompute_cf_times(remaining, settle, bond.day_count)
    implied_ytm = solve_ytm(
        bond, remaining, settle, dirty_price, compounding_freq=m_int, cf_times=cf_times
    )

    _, _, weighted_time, convexity_num = _pv_and_derivatives_from_ytm(
        cf_times, implied_ytm, m_int
    )
    mac_dur, mod_dur, dv01, conv = _compute_risk_metrics(
        cf_times, implied_ytm, m_int, dirty_price, weighted_time, convexity_num
    )

    return BondValuationResult(
        bond_id=bond.bond_id,
        settlement_date=settle,
        dirty_price=dirty_price,
        clean_price=clean_price,
        accrued_interest=accrued,
        ytm=implied_ytm,
        macaulay_duration=mac_dur,
        modified_duration=mod_dur,
        dv01=dv01,
        convexity=conv,
        remaining_cash_flows=remaining,
        pricing_mode="CURVE",
    )
