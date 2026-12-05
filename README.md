# High-Precision Bond Pricing Engine (Yubi Challenge — Problem 1)

A deterministic, zero-dependency Python 3.11 fixed-income pricing engine built on 28-digit `decimal.Decimal` arithmetic. It supports market zero-coupon curves, complex bond term-sheet conventions, ISDA/ICMA day-count fractions, dynamic cash-flow schedules, safeguarded YTM solving, and price elasticity of demand clearing analytics.

## Repository Structure

```text
.
├── README.md                 # Architecture overview & one-command execution
├── SUBMISSION.md             # Concise engineering write-up (<= 800 words)
├── Dockerfile                # Pinned Python 3.11.9-slim reproducible container
├── pyproject.toml            # Strict Python 3.11 specification (zero external runtime deps)
├── Makefile                  # Convenience targets (`make run`, `make test`, `make docker-run`)
├── data/
│   ├── sample_market_curve.json
│   └── sample_bonds.json
├── src/
│   ├── models.py             # Immutable dataclasses, enums, input validation
│   ├── daycount.py           # ACT/ACT (ISDA), ACT/365, ACT/360, 30/360, 30E/360 & calendars
│   ├── schedule.py           # Bullet, zero-coupon, step-up, amortizing, EOM & stub schedules
│   ├── market_data.py        # Zero-coupon YieldCurve & exact Decimal discount factors
│   ├── pricing.py            # Dirty/clean price, accrued interest, Newton+Bisection YTM, DV01/Dur
│   ├── elasticity.py         # Point/arc price elasticity & primary issuance clearing solver
│   ├── benchmark.py          # Out-of-sample 1,000-bond stress & latency percentile benchmark
│   └── main.py               # End-to-end CLI entrypoint
└── tests/
    ├── test_daycount.py      # Day-count & business-day edge cases
    ├── test_schedule.py      # Schedule, stub, EOM, step-up, amortization invariants
    ├── test_pricing.py       # Par pricing, clean/dirty parity, YTM round-trip invariants
    └── test_elasticity.py    # Demand elasticity & auction clearing convergence tests
```

## Architectural Execution Flow

1. **Market Data & Term Sheets (`models.py`, `market_data.py`)**: Parses immutable `BondTermSheet` objects and constructs a `YieldCurve` with linear spot interpolation and exact `Decimal` discount factors.
2. **Schedule & Day-Count Engine (`daycount.py`, `schedule.py`)**: Generates cash flows backward from maturity to preserve End-Of-Month (EOM) alignment, handles short front stubs, applies holiday/weekend conventions, and tracks step-up coupons and principal amortization.
3. **Pricing & Risk Engine (`pricing.py`)**: Computes exact accrued interest, discounts future cash flows onto the settlement date, solves implied YTM via bracket-safeguarded Newton-Raphson, and calculates Macaulay/Modified Duration, Convexity, and DV01.
4. **Price Elasticity of Demand (`elasticity.py`)**: Evaluates bond demand sensitivity ($E_d = \frac{dQ/Q}{dP/P}$ and yield semi-elasticity) and solves for primary-issuance market-clearing price/yield.

## One-Command Execution

### Option A: Docker (Fully Isolated & Pinned)
```bash
docker build -t yubi-bond-engine . && docker run --rm yubi-bond-engine
```

### Option B: Local Python 3.11 (Zero External Dependencies)
```bash
make run
```
Or directly on Windows PowerShell / Linux / macOS:
```bash
python -m unittest discover -s tests -v; python -m src.main
```
