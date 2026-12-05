**Submission Header:** Problem 1 – High-Precision Bond Pricing Engine  
**Candidate Name:** Edupuganti Aswitha Chandra  
**Institution & Roll Identifier:** VIT-AP | 23BCE9714  
**GitHub Repository Link:** https://github.com/ASWITHACHANDRA/yubi-1  
**Target Commit Hash:** b1d579197bc85b7f41b74047ea7eb38181c13f56

## 1. Problem Definition
Fixed-income pricing in institutional platforms requires exact determinism, strict adherence to market conventions, and fast portfolio throughput. Standard floating-point arithmetic introduces rounding drift, while naive schedules fail on stubs, leap years, step-up coupons, and amortization. Additionally, primary bond distribution depends on investor price elasticity of demand to determine market-clearing yields and prices.

## 2. Solution Approach with Usecase
From an issuer or desk user's perspective:
1. Load a market zero-coupon yield curve (`sample_market_curve.json`) and bond term sheets (`sample_bonds.json`).
2. Generate deterministic cash-flow schedules with business-day adjustments, EOM preservation, step-up coupons, and amortization.
3. Price each bond on the curve (plus credit spread) and by YTM, outputting Dirty/Clean Price, Accrued Interest, YTM, Duration, Convexity, and DV01.
4. Model institutional demand via `LogitYieldDemandModel` or `IsoelasticDemandModel` to compute point price elasticity and solve the auction clearing price for a target issue size.

**Key Trade-Off & Rationale:** Built on Python 3.11's C-accelerated 28-digit `decimal.Decimal` (`libmpdec`) with zero third-party runtime dependencies instead of IEEE-754 `float64` or C++ bindings. This guarantees zero binary rounding drift and instant reproducible builds while meeting sub-3ms p50 single-bond latency.

## 3. User Interface Design
Provided as a structured CLI (`python -m src.main`) outputting aligned valuation tables, demand-clearing metrics, and stress-benchmark telemetry, backed by clean Python module APIs (`price_bond_by_curve`, `price_bond_by_ytm`, `analyze_bond_elasticity`).

## 4. System Architecture & Technical Approach
- **Day Counts (`src/daycount.py`):** Exact ISDA `ACT/ACT` (split across leap 366 / non-leap 365 years), `ACT/365`, `ACT/360`, `30/360`, `30E/360`, and `FOLLOWING`, `MODIFIED_FOLLOWING`, `PRECEDING` calendar rules.
- **Schedule Engine (`src/schedule.py`):** Backward generation from `maturity_date` preserves EOM dates (e.g., Feb 29 -> Aug 31) and naturally creates short front stubs.
- **Valuation & YTM Solver (`src/pricing.py`):** Forward-to-settlement discounting $DF(\text{settle} \to t) = DF(0 \to t)/DF(0 \to \text{settle})$. YTM inversion uses analytical derivatives inside a safeguarded $[y_{\text{low}}, y_{\text{high}}]$ bracket with bisection fallback. Precomputing `(t, amount)` pairs once per valuation eliminates redundant calendar math inside Newton loops.
- **Demand Elasticity (`src/elasticity.py`):** Computes central-difference point elasticity $E_d = (dQ/dP)(P/Q)$, yield semi-elasticity, and bisection-based market clearing where $Q(P(y), y) = Q_{\text{target}}$.

## 5. Invariants, Concurrency & Edge Conditions
- **Non-Negotiable Invariants:**
  - Principal conservation: $\sum \text{principal\_amount} = \text{face\_value}$.
  - Price identity: $|\text{Clean} + \text{Accrued} - \text{Dirty}| \le 10^{-12}$.
  - Monotonicity: strictly decreasing price wrt yield ($y_1 < y_2 \implies P_1 > P_2$).
  - YTM round-trip parity: $|P(\text{solve\_ytm}(P)) - P| < 10^{-9}$.
- **Concurrency & Thread-Safety:** All term sheets (`BondTermSheet`), cash flows, and valuation results are immutable `@dataclass(frozen=True)` structures with pure stateless functions, allowing lock-free parallelization across cores.
- **Edge Cases Tested:** Leap-year `ACT/ACT` splits, month-boundary `MODIFIED_FOLLOWING` rollbacks, short front stubs, zero-coupon bonds, step-up + amortizing PTCs, negative (`-1.5%`) and distressed (`45%`) yields, matured-bond rejection, and unachievable supply rejection.

## 6. Empirical Benchmarks & Performance Metrics
Measured on Python 3.11.0 (Windows 11, single-threaded, `Decimal` 28-digit precision) across **1,000 randomized out-of-sample bonds** (2–15Y tenors, mixed conventions):
- **Unit & Invariant Suite:** 22/22 tests passed in `0.031s`.
- **Throughput:** `329.4 bonds/sec` (full curve valuation + YTM Newton inversion + DV01/Duration/Convexity).
- **Latency Percentiles:** `p50 = 2,246.8 us`, `p95 = 8,829.7 us`, `p99 = 13,515.9 us`.
- **Max YTM Round-Trip Error:** `9.98e-13`; **Invariant Failures:** `0 / 1,000`.

## 7. Trade-Off Analysis & Scalability Limits
- **Trade-Off:** 28-digit `Decimal` provides exact accounting parity at ~5–10x the CPU cost of raw `float64`.
- **10x Scale Bottlenecks & Remediation:** At 10x–100x throughput (e.g., 10,000+ bonds/sec), Python loop overhead and repeated `Decimal.exp()` calls dominate. Remediation: (1) shard stateless `BondTermSheet` batches across `ProcessPoolExecutor` workers, and (2) replace inner `Decimal.exp()` loops with Cython/Rust SIMD `float64` pricing kernels for intraday risk while retaining `Decimal` for official settlement pricing.

## 8. AI Assistance Audit Log (Mandatory)
- **Tools Utilized:** Antigravity (Gemini 4 Hydrogen) for modular scaffolding, test generation, and documentation structuring.
- **Diagnosed Bug & Fix:** Initial accrued-interest calculation used `year_fraction(cf.accrual_start, settlement_date)` whenever `settlement_date < cf.payment_date`. When a coupon's `payment_date` rolled forward past `accrual_end` over a weekend/holiday, settling between `accrual_end` and `payment_date` caused over-accrual beyond the period coupon. **Fix:** Clamped accrual cutoff to `min(settlement_date, cf.accrual_end)` in `compute_accrued_interest` (`src/pricing.py`) and enforced bracket safeguarding on Newton-Raphson so extreme yields never violate $1 + y/m > 0$.
