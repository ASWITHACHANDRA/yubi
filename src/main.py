"""One-command end-to-end CLI runner for the High-Precision Bond Pricing Engine."""

from __future__ import annotations

import argparse
import json
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Tuple

from src.benchmark import run_benchmark
from src.elasticity import LogitYieldDemandModel, analyze_bond_elasticity
from src.market_data import YieldCurve
from src.models import (
    BondTermSheet,
    BusinessDayConvention,
    CouponFrequency,
    DayCountConvention,
)
from src.pricing import price_bond_by_curve


def load_curve(path: Path) -> YieldCurve:
    """Load a YieldCurve definition from JSON."""
    payload = json.loads(path.read_text(encoding="utf-8"))
    val_date = date.fromisoformat(payload["valuation_date"])
    day_count = DayCountConvention(payload["day_count"])
    compounding = payload.get("compounding", "CONTINUOUS")
    tenor_rates = [(Decimal(t), Decimal(r)) for t, r in payload["tenor_rates"]]
    return YieldCurve(
        valuation_date=val_date,
        tenor_rates=tenor_rates,
        day_count=day_count,
        compounding=compounding,
    )


def load_bonds(path: Path) -> List[Tuple[BondTermSheet, Decimal]]:
    """Load sample bond term sheets and credit spreads from JSON."""
    items: List[Dict[str, Any]] = json.loads(path.read_text(encoding="utf-8"))
    result: List[Tuple[BondTermSheet, Decimal]] = []

    for item in items:
        steps = tuple(
            (date.fromisoformat(dt), Decimal(rate))
            for dt, rate in item.get("step_coupons", [])
        )
        amort = {
            date.fromisoformat(dt): Decimal(frac)
            for dt, frac in item.get("amortization_fractions", {}).items()
        }
        bond = BondTermSheet(
            bond_id=item["bond_id"],
            issue_date=date.fromisoformat(item["issue_date"]),
            maturity_date=date.fromisoformat(item["maturity_date"]),
            face_value=Decimal(item["face_value"]),
            coupon_rate=Decimal(item["coupon_rate"]),
            frequency=CouponFrequency(item["frequency"]),
            day_count=DayCountConvention(item["day_count"]),
            business_day_rule=BusinessDayConvention(item["business_day_rule"]),
            end_of_month=item.get("end_of_month", True),
            settlement_days=item.get("settlement_days", 1),
            step_coupons=steps,
            amortization_fractions=amort,
        )
        spread = Decimal(item.get("credit_spread", "0"))
        result.append((bond, spread))

    return result


def main() -> int:
    parser = argparse.ArgumentParser(
        description="High-Precision Deterministic Bond Pricing & Demand Elasticity Engine"
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=Path("data"),
        help="Directory containing sample_market_curve.json and sample_bonds.json",
    )
    parser.add_argument(
        "--benchmark-count",
        type=int,
        default=1000,
        help="Number of out-of-sample bonds to price in the stress benchmark",
    )
    args = parser.parse_args()

    curve = load_curve(args.data_dir / "sample_market_curve.json")
    bond_entries = load_bonds(args.data_dir / "sample_bonds.json")

    print("=" * 84)
    print(f"HIGH-PRECISION BOND PRICING ENGINE  |  Valuation Date: {curve.valuation_date}")
    print("=" * 84)
    print(
        f"{'Bond ID':<18} {'Settle':<11} {'Dirty':>10} {'Clean':>10} "
        f"{'Accrued':>9} {'YTM%':>8} {'ModDur':>7} {'DV01':>8}"
    )
    print("-" * 84)

    valuations = []
    for bond, spread in bond_entries:
        res = price_bond_by_curve(bond, curve, credit_spread=spread)
        valuations.append((bond, res))
        print(
            f"{res.bond_id:<18} {str(res.settlement_date):<11} "
            f"{res.dirty_price:>10.4f} {res.clean_price:>10.4f} "
            f"{res.accrued_interest:>9.4f} {res.ytm * 100:>8.4f} "
            f"{res.modified_duration:>7.4f} {res.dv01:>8.4f}"
        )

    # Price Elasticity of Demand & Primary Issuance Clearing Demonstration on Bond #1
    primary_bond, primary_val = valuations[0]
    demand_model = LogitYieldDemandModel(
        max_demand=Decimal("500000000"),   # 500M max institutional order book
        mid_yield=primary_val.ytm,
        steepness=Decimal("250"),          # Sensitivity per unit yield change
    )
    target_issue_size = Decimal("300000000")  # 300M issuance target
    elasticity = analyze_bond_elasticity(
        bond=primary_bond,
        settlement_date=primary_val.settlement_date,
        reference_ytm=primary_val.ytm,
        demand_model=demand_model,
        target_supply=target_issue_size,
    )

    print("\n" + "=" * 84)
    print(f"PRICE ELASTICITY OF DEMAND & AUCTION CLEARING  |  Bond: {primary_bond.bond_id}")
    print("=" * 84)
    print(f"Reference Dirty Price     : {elasticity.reference_price:.4f}")
    print(f"Reference Yield (YTM)     : {elasticity.reference_yield * 100:.4f}%")
    print(f"Reference Demand          : {elasticity.reference_demand:,.2f}")
    print(f"Point Price Elasticity Ed : {elasticity.point_price_elasticity:.4f} (dQ/Q per dP/P)")
    print(f"Yield Semi-Elasticity     : {elasticity.yield_semi_elasticity:.4f} (dQ/Q per unit dy)")
    print(f"Target Issuance Size      : {elasticity.target_supply:,.2f}")
    print(f"Clearing Dirty Price      : {elasticity.clearing_price:.4f}")
    print(f"Clearing Yield (YTM)      : {elasticity.clearing_yield * 100:.4f}%")

    # Out-of-sample Stress Benchmark
    report = run_benchmark(num_bonds=args.benchmark_count, seed=42)
    print("\n" + "=" * 84)
    print(f"OUT-OF-SAMPLE STRESS BENCHMARK ({report.total_bonds} randomized bonds)")
    print("=" * 84)
    print(f"Pricing Throughput        : {report.throughput_bonds_per_sec:,.1f} bonds/sec")
    print(f"Latency p50 / p95 / p99   : {report.p50_us:.1f} us / {report.p95_us:.1f} us / {report.p99_us:.1f} us")
    print(f"Max YTM Round-Trip Error  : {report.max_roundtrip_error:.2e}")
    print(f"Invariant Failures        : {report.invariant_failures}")
    print("=" * 84)

    return 0 if report.invariant_failures == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
