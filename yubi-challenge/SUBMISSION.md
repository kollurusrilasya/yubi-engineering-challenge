# Submission

**Problem:** 5 – Autonomous Portfolio Management System
**Candidate Name:** KOLLURU SRI LASYA
**Institution & Roll Identifier:** VIT-AP University | 23BCE8219
**GitHub Repository Link:** `<<PENDING: add URL>>`
**Target Commit Hash:** `<<PENDING: freeze before Sunday 5:00 PM IST>>`

## 1. Problem Definition
Manage 50 synthetic client accounts for two simulated years (504 trading days) with cooperating agents, with zero compliance breaches and zero unsuitable trades. Markets move, so a limit can be crossed without any trade. I therefore separate an **active breach** (an executed trade that creates or worsens a violation, or is unsuitable; target and measured: 0) from a **passive excursion** (price drift only; measured and cured by risk-reducing trades). All data is synthetic.

## 2. Solution Approach with usecase
1. A client profile (risk band, horizon, monthly flow, restrictions) becomes an Investment Policy: permitted instruments, class caps, volatility budget.
2. Daily: MarketData validates prices; Risk tracks drawdown and de-risk mode; Strategy proposes orders; Compliance approves or rejects with reason codes; Execution fills only signed approvals; an independent verifier replays the audit log.
3. Usecase: a client excluding speculative assets can never hold them, even if the strategy asks.

Trade-offs: deterministic rule-based agents, not LLMs (reproducible, auditable); synchronous in-process bus, not async (determinism); integer paise, not floats (exact accounting).

## 3. User Interface Design
CLI (`make run`) plus JSON and Markdown reports. No web dashboard in this submission.

## 4. System Architecture & Technical Approach
Six agents: MarketData, Suitability, Risk, Strategy, Compliance, Execution. Strategy has only a read-only ledger view; the bus drops messages from unauthorised senders.

- **Market (synthetic):** two-state Markov regimes, Student-t(5) shocks, Ornstein–Uhlenbeck yields and spreads, bond return ≈ y·Δt − D·Δy + ½C·Δy².
- **Risk:** EWMA covariance Σₜ = λΣₜ₋₁ + (1−λ)rrᵀ, λ = 0.94; σₚ = √(wᵀΣw).
- **Allocation:** band mix, inverse-volatility split, exact piecewise-linear projection onto caps, illiquid cap, volatility-target scaling.
- **Costs:** N·(commission + half-spread) + Y·σ·√(N/ADV)·N, rounded up.
- **Structures:** integer paise, SHA-256 hash-chained audit log, HMAC-signed approvals bound to ledger version.

## 5. Invariants, Concurrency & Edge Conditions
Each invariant has automated tests: cash ≥ 0; no shorts; exact accounting; one approval per fill; only suitable buys; no limit newly breached or worsened (monotone cure); one audited outcome per intent; same seed gives same audit hash; no look-ahead.

Targeted cases: NaN, negative, stale and 3× prices; five-day market halt; 35% crash; infeasible and one-rupee clients; forged, tampered, replayed and stale approvals; and a **rogue strategy** sending unsuitable, oversized, short, duplicate and spoofed orders for two years.

The verifier shares no code with the gate; a control test shows it flags violations when compliance is deliberately broken.

## 6. Empirical Benchmarks & Performance Metrics
Environment: Python 3.13.18, numpy 2.3.5, one cloud Xeon 2.3 GHz process. Ten unseen seed pairs, 50 clients × 504 days each; means across seeds (`benchmarks/results/BENCHMARKS.md`).

- Buy and hold: Sharpe 0.26, worst-client drawdown 18.1%, 14.3% of client-days in excursion (longest 357 days).
- Monthly rebalance only: 0.33, 14.8%, 2.5% (29 days).
- Full agent: 0.35, 14.0%, 0.44% (2 days).
- **Compliance:** 145,641 fills verified, 0 active breaches, 0 unsuitable trades. Rogue run: 70,815 intents, 60,501 rejected, 19,752 spoofed messages blocked, 0 breaches.
- Sharpe gain versus buy and hold: +0.090 ± 0.020 (10/10 seeds); versus monthly rebalancing +0.013 ± 0.018, **not significant**. The measured benefit is risk control, not return.
- Crisis scenario: worst drawdown 28.7%, above the 25% band limit; limits trigger de-risking, not a hard cap.
- Runtime 5.3 s median; gate latency p50 90 µs, p99 173 µs per order.

## 7. Trade-Off Analysis & Scalability Limits
- Exact arithmetic costs speed: about half of runtime is Decimal valuation.
- Targets use 95% of hard caps: fewer excursions, less risk budget used.
- De-risk cool-down resets the high-water mark, which can hide repeated slow losses.
- Market-on-close fills with modelled costs, not an order book.

At 10× (500 clients) runtime is 53 s, linear (0.21 ms per client-day); the audit log reaches 230k records in memory. Remedies: integer-vector valuation, account sharding across processes (ledger-version binding keeps this safe), database-backed audit store.

## 8. AI Assistance Audit Log
Tool: Claude (Anthropic) for design, code and tests. Claims above come from executed tests and benchmarks. Real defects found:
- **Allocation:** bisection projection returned weights summing to 2.0 for a 5e-68 target (found by Hypothesis); replaced with an exact solve.
- **Bus:** a rogue strategy injected fake fills that the audit logged as genuine; added sender authorisation.
- **Strategy:** it sent 80,541 orders blocked in de-risk mode; made it mode-aware.
- **Spec:** the Conservative band required equity its own rules excluded.
