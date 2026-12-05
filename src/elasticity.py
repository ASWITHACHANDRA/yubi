"""Price elasticity of demand models and primary-issuance clearing solver."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Protocol

from src.models import BondTermSheet, ElasticityResult
from src.pricing import price_bond_by_ytm


class DemandModel(Protocol):
    """Protocol for demand curves Q(price, ytm)."""

    def demand(self, price: Decimal, ytm: Decimal) -> Decimal:
        """Return investor quantity demanded at `(price, ytm)`."""


class IsoelasticDemandModel:
    """Constant price elasticity of demand model: Q(P) = Q0 * (P / P0)^elasticity."""

    def __init__(
        self,
        base_price: Decimal,
        base_demand: Decimal,
        elasticity: Decimal,
    ) -> None:
        if base_price <= Decimal("0"):
            raise ValueError("base_price must be positive")
        if base_demand <= Decimal("0"):
            raise ValueError("base_demand must be positive")
        if elasticity >= Decimal("0"):
            raise ValueError(
                f"Bond price elasticity must be negative (law of demand), got {elasticity}"
            )
        self.base_price = base_price
        self.base_demand = base_demand
        self.elasticity = elasticity

    def demand(self, price: Decimal, ytm: Decimal) -> Decimal:
        if price <= Decimal("0"):
            raise ValueError("price must be positive")
        ratio = price / self.base_price
        return self.base_demand * (self.elasticity * ratio.ln()).exp()


class LogitYieldDemandModel:
    """Institutional order-book demand curve keyed to bond yield:
    Q(y) = max_demand / (1 + exp(-steepness * (y - mid_yield))).
    Higher yield (lower price) attracts higher demand.
    """

    def __init__(
        self,
        max_demand: Decimal,
        mid_yield: Decimal,
        steepness: Decimal,
    ) -> None:
        if max_demand <= Decimal("0"):
            raise ValueError("max_demand must be positive")
        if steepness <= Decimal("0"):
            raise ValueError("steepness must be positive")
        self.max_demand = max_demand
        self.mid_yield = mid_yield
        self.steepness = steepness

    def demand(self, price: Decimal, ytm: Decimal) -> Decimal:
        exponent = -self.steepness * (ytm - self.mid_yield)
        # Clamp large positive exponents to avoid Decimal overflow
        if exponent > Decimal("100"):
            return Decimal("0")
        return self.max_demand / (Decimal("1") + exponent.exp())


def arc_price_elasticity(
    p1: Decimal,
    q1: Decimal,
    p2: Decimal,
    q2: Decimal,
) -> Decimal:
    """Compute midpoint (arc) price elasticity of demand between two (P, Q) observations."""
    if p1 <= Decimal("0") or p2 <= Decimal("0") or q1 <= Decimal("0") or q2 <= Decimal("0"):
        raise ValueError("Prices and quantities must all be positive")
    if p1 == p2:
        raise ValueError("Cannot compute arc elasticity when p1 == p2")

    pct_dq = (q2 - q1) / ((q1 + q2) / Decimal("2"))
    pct_dp = (p2 - p1) / ((p1 + p2) / Decimal("2"))
    return pct_dq / pct_dp


def analyze_bond_elasticity(
    bond: BondTermSheet,
    settlement_date: date,
    reference_ytm: Decimal,
    demand_model: DemandModel,
    target_supply: Decimal | None = None,
    yield_step: Decimal = Decimal("0.0001"),
) -> ElasticityResult:
    """Compute point price elasticity of demand and yield semi-elasticity around `reference_ytm`.

    Optionally solves for the market-clearing price & yield when `target_supply` is provided.
    """
    val_mid = price_bond_by_ytm(bond, settlement_date, reference_ytm)
    val_low_y = price_bond_by_ytm(bond, settlement_date, reference_ytm - yield_step)
    val_high_y = price_bond_by_ytm(bond, settlement_date, reference_ytm + yield_step)

    p_mid = val_mid.dirty_price
    q_mid = demand_model.demand(p_mid, reference_ytm)
    if q_mid <= Decimal("0"):
        raise ValueError("Reference demand must be positive to compute elasticity")

    p_high = val_low_y.dirty_price
    q_at_p_high = demand_model.demand(p_high, reference_ytm - yield_step)

    p_low = val_high_y.dirty_price
    q_at_p_low = demand_model.demand(p_low, reference_ytm + yield_step)

    # Central difference for point price elasticity: (dQ/dP) * (P/Q)
    dq_dp = (q_at_p_high - q_at_p_low) / (p_high - p_low)
    point_elasticity = dq_dp * (p_mid / q_mid)

    # Yield semi-elasticity: (dQ / Q) / dy (percentage demand gain per unit yield increase)
    dq_dy = (q_at_p_low - q_at_p_high) / (Decimal("2") * yield_step)
    yield_semi_elasticity = dq_dy / q_mid

    clearing_price = None
    clearing_yield = None
    if target_supply is not None:
        clearing_yield, clearing_price = solve_clearing_yield_and_price(
            bond, settlement_date, target_supply, demand_model
        )

    return ElasticityResult(
        reference_price=p_mid,
        reference_yield=reference_ytm,
        reference_demand=q_mid,
        point_price_elasticity=point_elasticity,
        yield_semi_elasticity=yield_semi_elasticity,
        clearing_price=clearing_price,
        clearing_yield=clearing_yield,
        target_supply=target_supply,
    )


def solve_clearing_yield_and_price(
    bond: BondTermSheet,
    settlement_date: date,
    target_supply: Decimal,
    demand_model: DemandModel,
    y_low: Decimal = Decimal("-0.05"),
    y_high: Decimal = Decimal("0.50"),
    tol: Decimal = Decimal("1e-8"),
    max_iter: int = 80,
) -> tuple[Decimal, Decimal]:
    """Solve market-clearing (yield, dirty_price) where Q(P(y), y) == target_supply."""
    if target_supply <= Decimal("0"):
        raise ValueError(f"target_supply must be positive, got {target_supply}")

    def excess_demand(y: Decimal) -> tuple[Decimal, Decimal]:
        val = price_bond_by_ytm(bond, settlement_date, y)
        q = demand_model.demand(val.dirty_price, y)
        return q - target_supply, val.dirty_price

    ed_low, _ = excess_demand(y_low)
    ed_high, _ = excess_demand(y_high)
    if ed_low > Decimal("0") or ed_high < Decimal("0"):
        raise ValueError(
            f"target_supply={target_supply} cannot be cleared within yield range [{y_low}, {y_high}]"
        )

    lo, hi = y_low, y_high
    mid = (lo + hi) / Decimal("2")
    mid_price = Decimal("0")
    for _ in range(max_iter):
        mid = (lo + hi) / Decimal("2")
        ed_mid, mid_price = excess_demand(mid)
        if abs(ed_mid) <= tol * target_supply:
            return mid, mid_price
        if ed_mid < Decimal("0"):
            lo = mid
        else:
            hi = mid

    return mid, mid_price
