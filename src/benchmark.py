"""Throughput, latency percentile, and out-of-sample invariant benchmark suite."""

from __future__ import annotations

import random
import statistics
import time
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import List

from src.market_data import YieldCurve
from src.models import (
    BondTermSheet,
    BusinessDayConvention,
    CouponFrequency,
    DayCountConvention,
)
from src.pricing import price_bond_by_curve, price_bond_by_ytm


@dataclass(frozen=True)
class BenchmarkReport:
    """Summary statistics from deterministic out-of-sample stress benchmarking."""

    total_bonds: int
    total_seconds: float
    throughput_bonds_per_sec: float
    p50_us: float
    p95_us: float
    p99_us: float
    max_roundtrip_error: Decimal
    invariant_failures: int


def generate_out_of_sample_bonds(
    count: int,
    valuation_date: date,
    seed: int = 42,
) -> List[BondTermSheet]:
    """Deterministically generate `count` diverse out-of-sample bond term sheets."""
    rng = random.Random(seed)
    day_counts = list(DayCountConvention)
    biz_rules = list(BusinessDayConvention)
    frequencies = [
        CouponFrequency.ZERO,
        CouponFrequency.ANNUAL,
        CouponFrequency.SEMI_ANNUAL,
        CouponFrequency.QUARTERLY,
    ]

    bonds: List[BondTermSheet] = []
    for idx in range(count):
        issue_offset_days = rng.randint(30, 1095)
        tenor_years = rng.randint(2, 15)
        issue_dt = valuation_date - timedelta(days=issue_offset_days)
        maturity_dt = valuation_date + timedelta(days=365 * tenor_years + rng.randint(15, 180))

        freq = rng.choice(frequencies)
        coupon = Decimal("0") if freq == CouponFrequency.ZERO else Decimal(
            f"{rng.uniform(0.04, 0.12):.4f}"
        )
        dc = rng.choice(day_counts)
        rule = rng.choice(biz_rules)

        bonds.append(
            BondTermSheet(
                bond_id=f"STRESS-{idx:05d}",
                issue_date=issue_dt,
                maturity_date=maturity_dt,
                face_value=Decimal("1000.00"),
                coupon_rate=coupon,
                frequency=freq,
                day_count=dc,
                business_day_rule=rule,
                end_of_month=rng.choice([True, False]),
                settlement_days=rng.choice([0, 1, 2]),
            )
        )
    return bonds


def run_benchmark(num_bonds: int = 1000, seed: int = 42) -> BenchmarkReport:
    """Benchmark curve valuation + YTM inversion + invariant checks across `num_bonds`."""
    valuation_date = date(2026, 12, 5)
    curve = YieldCurve(
        valuation_date=valuation_date,
        tenor_rates=[
            (Decimal("0.25"), Decimal("0.064")),
            (Decimal("1.0"), Decimal("0.067")),
            (Decimal("3.0"), Decimal("0.070")),
            (Decimal("5.0"), Decimal("0.072")),
            (Decimal("10.0"), Decimal("0.074")),
        ],
    )
    bonds = generate_out_of_sample_bonds(num_bonds, valuation_date, seed=seed)

    latencies_us: List[float] = []
    max_err = Decimal("0")
    failures = 0

    start_all = time.perf_counter()
    for idx, bond in enumerate(bonds):
        spread = Decimal(f"0.0{idx % 3}5")
        t0 = time.perf_counter()
        res = price_bond_by_curve(bond, curve, credit_spread=spread)
        t1 = time.perf_counter()
        latencies_us.append((t1 - t0) * 1_000_000.0)

        # Verify key invariants without inflating timed section
        if res.dirty_price <= Decimal("0") or res.accrued_interest < Decimal("0"):
            failures += 1
        if abs((res.clean_price + res.accrued_interest) - res.dirty_price) > Decimal("1e-12"):
            failures += 1

        roundtrip = price_bond_by_ytm(bond, res.settlement_date, res.ytm)
        err = abs(roundtrip.dirty_price - res.dirty_price)
        if err > max_err:
            max_err = err
        if err > Decimal("1e-7"):
            failures += 1

    total_sec = time.perf_counter() - start_all
    latencies_sorted = sorted(latencies_us)
    n = len(latencies_sorted)

    p50 = statistics.median(latencies_sorted)
    p95 = latencies_sorted[min(n - 1, int(0.95 * n))]
    p99 = latencies_sorted[min(n - 1, int(0.99 * n))]

    return BenchmarkReport(
        total_bonds=num_bonds,
        total_seconds=total_sec,
        throughput_bonds_per_sec=num_bonds / sum(u / 1_000_000.0 for u in latencies_us),
        p50_us=p50,
        p95_us=p95,
        p99_us=p99,
        max_roundtrip_error=max_err,
        invariant_failures=failures,
    )
