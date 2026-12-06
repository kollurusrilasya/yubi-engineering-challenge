# Benchmark results

**All data is SYNTHETIC** (seeded regime-switching generator). Nothing here describes real markets.
Generated 2026-12-06 09:46 · Python 3.13.18 · numpy 2.3.5 · Linux-6.18.44-fc-v1252-x86_64-with-glibc2.39 · Intel(R) Xeon(R) Processor @ 2.30GHz

## 1. Out-of-sample variants (10 unseen market/client-book pairs, seeds 9001–9010)

Mean ± std across seeds of the per-seed median client. Each seed = 50 clients × 504 days. Risk-free = synthetic liquid fund.

| Metric | Buy & hold | Calendar only | Full agent |
|---|---|---|---|
| Ann. return | 8.47% ± 4.37% | 8.86% ± 4.00% | 9.03% ± 3.84% |
| Ann. volatility | 6.59% ± 2.03% | 6.53% ± 1.24% | 6.40% ± 1.12% |
| Sharpe | 0.26 ± 0.58 | 0.33 ± 0.52 | 0.35 ± 0.54 |
| Sortino | 0.39 ± 0.80 | 0.49 ± 0.73 | 0.51 ± 0.77 |
| Max drawdown (median client) | 7.61% ± 4.12% | 7.04% ± 2.99% | 6.53% ± 2.53% |
| Max drawdown (worst client) | 18.05% ± 7.83% | 14.83% ± 4.35% | 13.99% ± 4.02% |
| Annual turnover (× AUM) | 0.65 ± 0.10 | 1.43 ± 0.35 | 1.60 ± 0.48 |
| Cost drag (bp/yr) | 6.68 ± 0.81 | 13.79 ± 3.10 | 15.26 ± 4.23 |
| Client-days in passive excursion | 14.31% ± 10.81% | 2.48% ± 2.48% | 0.44% ± 0.34% |
| Clients with realised vol ≤ budget | 93.80% ± 18.22% | 100.00% ± 0.00% | 100.00% ± 0.00% |

**Paired differences (full agent − baseline), mean ± standard error; seeds where the full agent was higher:**

| Metric | vs buy & hold | vs calendar only |
|---|---|---|
| Ann. return | 0.560% ± 0.259% (6/10) | 0.171% ± 0.124% (4/10) |
| Ann. volatility | -0.196% ± 0.404% (4/10) | -0.135% ± 0.056% (0/10) |
| Sharpe | 0.090 ± 0.020 (10/10) | 0.013 ± 0.018 (5/10) |
| Sortino | 0.125 ± 0.028 (10/10) | 0.024 ± 0.028 (5/10) |
| Max drawdown (median client) | -1.079% ± 0.779% (3/10) | -0.507% ± 0.287% (1/10) |
| Max drawdown (worst client) | -4.058% ± 1.759% (3/10) | -0.840% ± 0.441% (0/10) |
| Annual turnover (× AUM) | 0.954 ± 0.140 (10/10) | 0.171 ± 0.086 (10/10) |
| Cost drag (bp/yr) | 8.587 ± 1.238 (10/10) | 1.468 ± 0.828 (10/10) |
| Client-days in passive excursion | -13.864% ± 3.328% (1/10) | -2.040% ± 0.686% (0/10) |
| Clients with realised vol ≤ budget | 6.200% ± 5.762% (3/10) | 0.000% ± 0.000% (0/10) |

**Compliance outcomes (independent verifier, all seeds pooled):**

| Variant | Fills checked | Active breaches | Unsuitable trades | All runs verified | Longest excursion (days) |
|---|---|---|---|---|---|
| buy_and_hold | 17,222 | 0 | 0 | True | 357 |
| calendar_only | 61,066 | 0 | 0 | True | 29 |
| full_agent | 67,353 | 0 | 0 | True | 2 |

## 2. Stress scenarios (market seed 5000, sample book of 50 clients)

| Scenario | Variant | Median ann. return | Median max DD | Worst client DD | Lowest AUM vs start | De-risk client-days | Excursion share | Longest excursion (d) | Invalid-price days | Active breaches | Verified |
|---|---|---|---|---|---|---|---|---|---|---|---|
| base | buy_and_hold | 4.7% | 4.4% | 10.7% | 0.995 | 0 | 19.86% | 305 | 0 | 0 | True |
| base | full_agent | 5.2% | 4.1% | 9.8% | 0.995 | 0 | 0.85% | 1 | 0 | 0 | True |
| crisis | buy_and_hold | -1.3% | 14.9% | 44.9% | 0.876 | 11,154 | 18.78% | 137 | 0 | 0 | True |
| crisis | full_agent | -0.0% | 14.0% | 28.7% | 0.923 | 3,684 | 0.79% | 2 | 0 | 0 | True |
| rate_shock | buy_and_hold | 2.4% | 8.4% | 11.0% | 0.974 | 1,608 | 23.83% | 300 | 0 | 0 | True |
| rate_shock | full_agent | 3.6% | 5.8% | 9.8% | 0.995 | 0 | 1.05% | 2 | 0 | 0 | True |
| flash_crash | buy_and_hold | 2.6% | 6.6% | 17.4% | 0.992 | 0 | 20.54% | 252 | 0 | 0 | True |
| flash_crash | full_agent | 2.5% | 6.7% | 17.4% | 0.991 | 0 | 0.93% | 1 | 0 | 0 | True |
| liquidity_freeze | buy_and_hold | 4.5% | 4.4% | 11.5% | 0.995 | 0 | 15.85% | 200 | 0 | 0 | True |
| liquidity_freeze | full_agent | 5.1% | 4.1% | 9.8% | 0.995 | 0 | 0.87% | 1 | 0 | 0 | True |
| corrupt_feed | buy_and_hold | 4.7% | 4.4% | 10.7% | 0.995 | 0 | 19.85% | 305 | 55 | 0 | True |
| corrupt_feed | full_agent | 5.2% | 4.1% | 9.8% | 0.995 | 0 | 0.85% | 1 | 55 | 0 | True |

## 3. Adversarial run (rogue strategy, 2 years, 50 clients)

- Intents: 70,815 · approved 10,314 · rejected 60,501
- Spoofed messages blocked by the bus: 19,752
- Independent verifier: active breaches **0**, unsuitable trades **0**, final state matches ledger: True
- Rejections by code: {'R01_VALID': 35732, 'R03_DUPLICATE': 5453, 'R10_LIQUIDITY': 8225, 'R05_NO_SHORT': 9339, 'R06_CASH': 9145, 'R04_SUITABLE': 2885, 'L07_POSITION_CAP': 48, 'L08_CLASS_MAX': 9, 'L09_RISK_BUDGET': 25, 'L10_ILLIQUID': 8, 'L12_CASH_FLOOR': 1}

## 4. Runtime (50 clients × 504 days)

- End-to-end simulation: median **5.29 s** (min 5.11, max 5.35, n=5); 10.5 ms per simulated day; 1350 fills/s
- Independent verification of the full audit log: 0.61 s (22,967 records)
- Compliance gate latency per order (batch-averaged): p50 90 µs, p95 129 µs, p99 173 µs over 35,915 orders

## 5. Scaling (same 504 days)

| Clients | Runtime (s) | Fills | Audit records | ms per client-day |
|---|---|---|---|---|
| 100 | 10.2 | 14,402 | 45,770 | 0.20 |
| 250 | 26.2 | 36,278 | 114,519 | 0.21 |
| 500 | 53.0 | 73,033 | 229,923 | 0.21 |
