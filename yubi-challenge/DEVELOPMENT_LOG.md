# DEVELOPMENT_LOG

Records architectural decisions, real bugs, fixes and validation results. Entries are only added for things that actually happened.

## AI tools used
- Claude (Anthropic), via claude.ai — architecture, code generation, test generation.

## Decisions

### D1 — Deterministic agents, no LLM in the trading path (Phase 0)
Compliance must be reproducible and auditable; an LLM would add nondeterminism and “fake AI”. Agents are rule/optimisation-based components with separate state and typed messages.

### D2 — Integer money in the ledger (Phase 0)
Cash in paise, quantities in micro-units, so the value-conservation invariant can be checked exactly rather than within a float tolerance.

### D3 — Active breach vs passive excursion (Phase 0)
Price moves can push a portfolio over a limit without any trade. We guarantee zero *active* breaches and report passive excursions, with a monotone-cure rule so the system can always trade back toward compliance.

### D4 — Synchronous in-process bus, single-threaded loop (Phase 0)
Determinism (same seed → same result hash) is an invariant. Parallelism by account shard is the documented scaling path.

### D5 — Multiplicative (proportional) projection instead of Euclidean (Phase 1)
Euclidean projection onto the bounds adds the same λ to every weight, so it gives weight to asset classes whose strategic target is 0. The proportional form clip(λ·xᵢ, loᵢ, hiᵢ) keeps zeros at zero and preserves the ratios of unconstrained weights.

### D6 — Band 1 (Conservative) holds no equity (Phase 1)
See B1. Band 1 = cash + fixed income only.

### D7 — Approvals bound to ledger version; batch approvals pre-number versions (Phase 2)
The i-th approval in a client's batch expects account version v0 + i, because each earlier approved fill bumps the version by exactly one. Any other change to the account in between (a deposit, a forged fill) makes later approvals stale, and Execution refuses them (E5).

### D8 — Pending withdrawals are liabilities; NAV_net = assets − pending (Phase 2)
A withdrawal request reduces NAV_net immediately (that is when the flow happens) and is paid from settlement cash when available. The strategy invests only NAV − pending, so the payout cash is never re-invested.

### D9 — Flow-adjusted drawdown in the RiskAgent (Phase 2)
Drawdown uses the wealth index I_t = I_{t−1}·NAV_t/(NAV_{t−1}+F_t), the same convention as `twr_returns`, so a contribution doesn't inflate the peak and a withdrawal doesn't look like a loss.

### D10 — Market-on-close execution (Phase 2)
Decisions use the close of day d and fill at that same close plus modelled costs (spread + square-root impact). This is a documented simplification; costs stand in for slippage. Compliance's cost estimate and the charged cost come from the same function, so Execution can check them for exact equality (E6).

## Bugs and AI corrections (all real, found during development)

### B1 — AI-generated spec contradiction: infeasible Conservative band (Phase 0 → found in Phase 1)
- **What the AI wrote:** the Phase 0 architecture (written by Claude) gave band 1 a 10% equity cap and an example mix with 10% equity, while also setting band 1's maximum instrument risk to 2.
- **Why it's wrong:** every equity instrument in the universe is rated ≥ 3, so suitability would exclude all of them and the 10% target could never be met.
- **How it was found:** while encoding `config/risk_bands.toml`, by checking which instruments each band can actually hold.
- **Fix:** band 1 is now cash + fixed income. Added `band_config_problems()`, which checks that every band's strategic class weight fits within the capacity of the instruments that band may hold, and the regression test `test_detects_band_rating_contradiction`.

### B2 — AI-generated projection bisection failed to converge (Phase 1)
- **What the AI wrote:** `proportional_project` solved for λ by 200-step bisection on [0, max(hiᵢ/xᵢ)].
- **Failure:** Hypothesis found x = [1, 1, 5.4e-68]. The bracket's upper end was ~1.8e67, and 200 halvings only narrow that to ~1e7, so the result was never reached. The function returned weights summing to **2.0** instead of 1.0.
- **Diagnosis:** bisection gives *absolute* precision relative to the starting bracket, and the bracket scales with 1/min(x).
- **Fix:** replaced it with an exact solve. g(λ) is piecewise linear, so we evaluate it at the sorted breakpoints, find the bracketing segment and solve the linear piece in closed form. Targets below 1e-12·max(x) are treated as zero (`effective_targets`). Regression test: `test_projection_regression_tiny_target`.

### B3 — AI-generated Sharpe ratio of 6.9e16 on a constant series (Phase 1)
- **What the AI wrote:** `sharpe()` returned 0 only when `std == 0`.
- **Failure:** `np.std` of a constant float array is ~1e-19, not exactly 0, so the function returned 6.9e16. Caught by `test_sharpe_sign_and_zero_vol`.
- **Fix:** dispersion below 1e-12 is treated as zero, in both `sharpe` and `sortino`.

### B4 — AI-written test asserted the wrong expected value (Phase 1)
- The first draft of `test_rebalance_trigger` asserted a rebalance for a 15% relative drift, but the band is 25%, so the expected value was wrong. The first attempted fix contradicted its own comment. It was caught on review before running, and rewritten as two tests with values that are unambiguous. Lesson: AI-written tests need the same scrutiny as AI-written code.

### B5 — AI-designed strategy deadlocked against its own compliance rule (Phase 2)
- **Symptom:** the first full 50-client × 504-day run (market seed 42) completed with **4,387 compliance rejections** out of 12,488 intents, 1,729 client-days in passive excursion, and accounts stuck in an excursion for up to 195 days. No violating order executed, but the system was not managing portfolios properly.
- **Diagnosis** (rejections broken down by side and limit code):
  1. Targets were set at 99.5% of each hard cap (`target_buffer = 0.995`). An ordinary 1% daily price move pushed positions over their caps, creating constant passive excursions.
  2. The strategy emitted sells in fixed universe order. While instrument Y was over its cap, selling a *different* instrument X first paid a cost that reduced NAV and so **raised Y's weight slightly**. The monotone-cure rule correctly rejected that as worsening an excursion (`SELL … L07_POSITION_CAP`: 1,389 rejections). The buys that depended on those sale proceeds then failed `R06_CASH` (1,639).
- **Fix:** targets now use 95% of hard caps, and sells are ordered by overweight, largest first, so the cure trade executes before any trade whose cost could nudge the excess.
- **Result** (same seeds): rejections fell to 34 / 37 / 94 for market seeds 42 / 7 / 2024; excursion client-days fell to 185 / 72 / 91; runtime dropped from 7.5 s to ~5 s.
- **Takeaway:** the compliance rule was right. The defect was in the AI-designed strategy, which didn't account for how the rule interacts with transaction costs.

### B6 — Gap found by mutation testing: end-to-end suitability test was vacuous (Phase 2)
Replacing the R04 suitability check with `if False:` was caught by the unit test `test_unsuitable_buy_rejected`, but **not** by the full-simulation test `test_no_unsuitable_buy_was_executed`. The honest strategy never proposes an unsuitable buy, so that test would pass even with compliance disabled. It is evidence the strategy behaves, not evidence the gate works. Planned for Phase 3: a rogue strategy that deliberately proposes unsuitable, oversized, short and duplicate orders for the whole run.

### B7 — Verifier crashed parsing AI-written audit payload (Phase 3)
The audit stored the risk-model covariance with `repr(x)` over a numpy array, which yields `"np.float64(5.06e-08)"`, an unparseable string. The replay verifier's first run failed with `ValueError: could not convert string to float`. Fix: serialise via `.tolist()` (Python floats). Lesson: the verifier forced the audit trail to be genuinely self-contained.

### B8 — Real bypass-by-spoofing found by the rogue-strategy run (Phase 3)
- **Symptom:** the first rogue run (market seed 42) made the verifier report **73,627 active breaches, 3,704 unsuitable trades, 20,448 invariant findings and 50 clients whose replayed state differed from the ledger.**
- **Diagnosis:** the Phase 2 bus let any agent publish any message type. The rogue strategy published forged `ApprovedOrder` and fabricated `Fill` messages. Execution correctly refused the forged approvals (9,876 refusals), and the Ledger was never altered by the fake fills, but the audit recorder logged every fake `Fill` as a genuine execution. The audit trail lied, so it was no longer evidence. The ledger and the audit disagreed.
- **Fix:** `MessageBus.publish` now records the handler's agent name as the message source, and `bus.restrict(type, sources)` drops messages from unauthorised senders before delivery. Blocked attempts are written to the audit log as `SPOOF_BLOCKED`.
- **Result (seeds 42 / 2024):** 0 active breaches, 0 unsuitable trades, 0 execution refusals, replayed state equals the ledger; 19,752 / 19,574 spoof attempts blocked.
- **Takeaway:** the Phase 2 design (written by Claude) treated the Execution signature check as sufficient and overlooked that the audit log was a second trust boundary.

### B9 — Mutation testing: suitability is defended twice (Phase 3)
Disabling R04 (suitability) alone did not fail `test_zero_breaches_under_attack`, because non-permitted instruments have a position cap of 0 and rule L07 blocks the same buys. It did fail `test_fuzz_gate_never_approves_a_breach` and `test_attack_was_real`. Disabling the "worsening" half of the monotone-cure rule failed four tests. Documented in docs/INVARIANTS.md.

### B10 — Strategy hammered the gate every day while in DE_RISK (Phase 4)
- **Symptom:** the first crisis-scenario run had **80,550 compliance rejections**, 80,541 of them `R11_DE_RISK`, and ran 4× slower (22.7 s vs ~5.7 s). The drift trigger fired 10,301 times.
- **Diagnosis:** compliance allows only sells and cash buys in DE_RISK. The strategy (AI-written, Phase 2) was mode-blind: it kept proposing buys of risky assets toward its half-volatility target, which could never be reached, so the drift trigger stayed on. Compliance was correct; the strategy was wrong.
- **Fix:** in DE_RISK the strategy now proposes only sells and cash buys. Rejections fell to 9. Regression test: `test_strategy_does_not_spam_blocked_orders_in_de_risk`.

### B11 — DE_RISK was effectively permanent (Phase 4)
- **Symptom:** after the B10 fix, 39 of 50 clients were still in DE_RISK on the last day of the crisis scenario (13,844 de-risk client-days).
- **Diagnosis:** exit required drawdown below half the limit, measured against a high-water mark that never resets. A de-risked portfolio earns cash-like returns and cannot climb back to near the old peak, so one drawdown made a client defensive for the rest of the horizon. This design gap came from my Phase 2 risk-agent spec.
- **Fix:** cool-down re-entry. After 63 days in DE_RISK, if drawdown is back within the limit, the client returns to NORMAL and the high-water mark resets (`derisk_cooldown_days`). Result: de-risk client-days 13,844 → 3,684, clients still de-risked at the end 39 → 0. Regression test: `test_clients_re_enter_after_cooldown`.
- **Trade-off (to state in SUBMISSION §7):** the reset forgives the old peak, so repeated slow drawdowns can each reset it. A hard portfolio-level loss floor would be a stricter design.

### B12 — Two AI-written mistakes in the scenario builder, caught on review before any run (Phase 4)
The first draft of `scenarios.py` (a) contained a nonsensical expression for the flash-crash rebound (`0.95 / 0.85 * 0.85 / 0.85 if False else …`), and (b) placed every shock one row late, assuming day *d* reads `prices[burn + d + 1]` when the MarketDataAgent reads `feed[burn + d]`. Both were fixed; `test_shocks_land_on_the_documented_days` now pins each shock to its exact row and size.

## Validation results

### Phase 1 (Fri 4 Dec 2026)
- `pytest`: **67 passed** in ~0.8 s (Python 3.13.18, numpy 2.3.5, pydantic 2.11.7, hypothesis 6.135.26).
- Property tests re-run with Hypothesis seeds 1–5 and with 3,000 examples each: all pass.
- Market generator: 754 days × 12 instruments in ~33 ms (seed 42).
- All 50 sample clients (seed 7) produce feasible allocations that satisfy instrument caps, class caps, the illiquidity cap, the cash floor and ex-ante vol ≤ vol target.

### Phase 2 (Sat 5 Dec 2026)
- `pytest`: **106 passed** in ~9 s (67 Phase 1 + 39 Phase 2).
- Full run, 50 clients × 504 days, market seed 42, client seed 7, measured with `python -m apms run`: 5.5 s; 7,267 fills; 34 compliance rejections; 0 execution refusals; 22,586 audit records; hash chain valid.
- Determinism: two runs with different random HMAC keys produce identical NAV matrices and an identical audit-chain head hash.
- These are Phase 2 engineering measurements only. Performance and benchmark results come in Phase 4.

### Phase 3 (Sat 5 – Sun 6 Dec 2026)
- `pytest`: **121 passed** in ~40 s (106 + 15 new: rogue strategy, verifier, fuzzing, edge cases).
- Independent verifier on honest runs, market seeds 42 / 7 / 2024: 7,267 / 6,173 / 6,142 fills checked, 0 findings, final state matches ledger. Verifier runtime ~0.7 s per run.
- Rogue strategy (seed 42): 70,815 intents, 10,314 approved, 60,501 rejected, 19,752 spoofed messages blocked, 0 active breaches, 0 unsuitable trades.
- Out-of-sample honest runs (market seeds 101, 202; client seeds 501, 502): verify clean.
- Control: with compliance deliberately broken, the verifier reports breaches, so a clean result is meaningful.
- Fuzz: 400 random orders per run against random portfolios, checked with the verifier's independent limit code; about 9% approved (36 of 400 in a probe), so approvals are actually exercised.
- Edge: corrupt feed (60 bad cells), 5-day full halt, 20-day stale quote, -35% crash that triggers DE_RISK, infeasible/tiny/withdraw-all clients, 1-day horizon.

### Phase 4 (Sun 6 Dec 2026)
- `pytest`: **133 passed** in ~52 s.
- Full benchmark (`python -m apms benchmark`, ~7 min) → `benchmarks/results/BENCHMARKS.md` and `benchmark_results.json`. Environment: Python 3.13.18, numpy 2.3.5, Intel Xeon @ 2.30 GHz (cloud container, 1 process).
- Out-of-sample: 10 market/client-book seed pairs (9001–9010), never used in development. Note that the allocation buffer (`target_buffer`) was tuned on market seeds 42/7/2024 in Phase 2; the OOS seeds were not touched.
- Independent verifier over 3 variants × 10 seeds: 145,641 fills checked, **0 active breaches, 0 unsuitable trades**.
- Full agent vs baselines (paired, 10 seeds): Sharpe +0.090 ± 0.020 vs buy-and-hold (higher on 10/10 seeds) but only +0.013 ± 0.018 vs calendar-only (5/10), so **no significant return advantage over a calendar rebalance**. The significant gains are risk-control: passive-excursion share 0.44% vs 2.48% (calendar) vs 14.3% (buy-and-hold), longest excursion 2 days vs 29 vs 357, worst-client drawdown 14.0% vs 14.8% vs 18.1%. Cost: turnover 1.60× vs 1.43× vs 0.65×, cost drag 15.3 vs 13.8 vs 6.7 bp/yr.
- Runtime (50 clients × 504 days): median 5.29 s (n=5); verifier 0.61 s; compliance gate p50 90 µs / p99 173 µs per order.
- Scaling: 100 / 250 / 500 clients → 10.2 / 26.2 / 53.0 s (linear, ≈0.21 ms per client-day).
- Profile (cProfile, 50 clients): ~48% of time is `money.notional_paise` (1.2 M exact-Decimal valuations), ~26% position valuation in `Ledger.nav_paise`, ~19% in `exposures`. Exact arithmetic is the bottleneck.

### Phase 5 (Sun 6 Dec 2026)
- `pytest`: **139 passed, 1 skipped** (the skipped test is the pre-freeze placeholder check, run with `APMS_FINAL=1`; it correctly failed while URL/SHA placeholders remained).
- SUBMISSION.md: first draft was 806 words (`wc -w`) / 820 (whitespace split), over the 800 limit; tightened to 753 / 764. Enforced by `tests/test_submission.py`, which also checks the 8 headings, header fields, and that headline numbers match `benchmarks/results/benchmark_results.json`.
- Clean virtualenv installed with `pip install --no-deps -r requirements.lock` (`pip check` clean); run command completed in 6.4 s with 0 breaches.
- **Not verified:** the Docker image build and `make run` itself, because the build workspace had a Docker client but no running daemon.
