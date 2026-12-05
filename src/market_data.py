"""Market data representation and deterministic zero-coupon yield curve."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Sequence, Tuple

from src.daycount import year_fraction
from src.models import DayCountConvention


class YieldCurve:
    """Zero-coupon spot yield curve with exact Decimal discount factor interpolation.

    Supports linear spot-rate interpolation with flat boundary extrapolation,
    and both CONTINUOUS (exp(-r*t)) and ANNUAL ((1+r)^(-t)) compounding.
    """

    def __init__(
        self,
        valuation_date: date,
        tenor_rates: Sequence[Tuple[Decimal, Decimal]],
        day_count: DayCountConvention = DayCountConvention.ACT_365,
        compounding: str = "CONTINUOUS",
    ) -> None:
        if not tenor_rates:
            raise ValueError("YieldCurve requires at least one (tenor, rate) point")
        comp = compounding.upper()
        if comp not in ("CONTINUOUS", "ANNUAL"):
            raise ValueError(f"Unsupported compounding '{compounding}'; use CONTINUOUS or ANNUAL")

        sorted_points = sorted(tenor_rates, key=lambda pt: pt[0])
        for i, (tenor, rate) in enumerate(sorted_points):
            if tenor <= Decimal("0"):
                raise ValueError(f"Curve tenor must be positive, got {tenor}")
            if comp == "ANNUAL" and rate <= Decimal("-1"):
                raise ValueError(f"Annual rate must exceed -100%, got {rate}")
            if i > 0 and tenor == sorted_points[i - 1][0]:
                raise ValueError(f"Duplicate tenor {tenor} in yield curve")

        self.valuation_date = valuation_date
        self.points: Tuple[Tuple[Decimal, Decimal], ...] = tuple(sorted_points)
        self.day_count = day_count
        self.compounding = comp

    def spot_rate(self, tenor_years: Decimal, spread: Decimal = Decimal("0")) -> Decimal:
        """Interpolate zero spot rate at `tenor_years` (years) plus parallel `spread`."""
        if tenor_years <= Decimal("0"):
            return self.points[0][1] + spread

        if tenor_years <= self.points[0][0]:
            return self.points[0][1] + spread

        if tenor_years >= self.points[-1][0]:
            return self.points[-1][1] + spread

        for idx in range(len(self.points) - 1):
            t0, r0 = self.points[idx]
            t1, r1 = self.points[idx + 1]
            if t0 <= tenor_years <= t1:
                weight = (tenor_years - t0) / (t1 - t0)
                return r0 + weight * (r1 - r0) + spread

        return self.points[-1][1] + spread

    def discount_factor(
        self,
        target_date: date,
        spread: Decimal = Decimal("0"),
        base_date: date | None = None,
    ) -> Decimal:
        """Compute exact Decimal discount factor from `base_date` (or valuation_date) to `target_date`."""
        origin = base_date if base_date is not None else self.valuation_date
        if target_date <= origin:
            return Decimal("1")

        t = year_fraction(origin, target_date, self.day_count)
        r = self.spot_rate(t, spread=spread)

        if self.compounding == "CONTINUOUS":
            return (-r * t).exp()
        # ANNUAL compounding: (1 + r)^(-t) = exp(-t * ln(1 + r))
        return (-t * (Decimal("1") + r).ln()).exp()

    def shifted(self, parallel_shift: Decimal) -> "YieldCurve":
        """Return a new YieldCurve shifted by `parallel_shift` across all tenors."""
        shifted_points = [(t, r + parallel_shift) for t, r in self.points]
        return YieldCurve(
            valuation_date=self.valuation_date,
            tenor_rates=shifted_points,
            day_count=self.day_count,
            compounding=self.compounding,
        )
