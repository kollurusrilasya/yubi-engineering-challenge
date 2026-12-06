# Autonomous Portfolio Management System (APMS)

**Yubi Engineering Campus Challenge — Problem 5**
Candidate: KOLLURU SRI LASYA · VIT-AP University · 23BCE8219
Repository: `<<PENDING: add GitHub URL>>` · Frozen commit: `<<PENDING: add SHA at freeze>>`

A multi-agent simulation that manages **50 client accounts over 504 trading days (two years)** and is built so that **no executed trade can breach a compliance limit or be unsuitable for its client**. Every claim is backed by automated tests and an independent replay verifier. **All market data is synthetic** (seeded generator); nothing here is real market data or investment advice.

## Run it (one command)

```bash
make run
```

This builds the pinned Docker image and runs the sample evaluation book (`data/sample/clients.json`, 50 clients) end to end, then independently replays the audit log. Measured run time: about 5–6 s simulation + 1 s verification (the 3-minute budget is mostly Docker build time).

Without Docker (Python ≥ 3.11):

```bash
python -m venv .venv && source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install --no-deps -r requirements.lock
PYTHONPATH=src python -m apms run --clients-file data/sample/clients.json --verify
```

Expected output (JSON; values are deterministic for the default seeds):
`fills: 7267`, `rejections: 34`, `audit_chain_valid: true`, and an `independent_verification` block with `ok: true`, `active_breaches: 0`, `unsuitable_trades: 0`, `final_state_matches: true`.

### Other commands

| Command | What it does |
|---|---|
| `make test` / `make test-local` | full automated suite (≈ 140 tests, ~50 s): unit, edge, invariant, adversarial, integration |
| `make bench` | full benchmark suite (~7 min) → `benchmarks/results/BENCHMARKS.md` + JSON |
| `make bench-quick` | reduced benchmark (~2 min) |
| `python -m apms run --market-seed 9001 --n-clients 50 --client-seed 8001 --verify` | out-of-sample run with new random seeds |
| `python -m apms run --clients-file my_clients.json --verify` | run on your own client book |

Custom client files are a JSON list; each record is validated at the boundary (invalid records fail loudly rather than propagate):

```json
{"client_id": "C001", "display_name": "Synthetic Client 01", "risk_band": 3, "horizon_years": 10.0,
 "initial_cash_paise": 5000000000, "monthly_flow_paise": 0,
 "restrictions": {"no_international": false, "no_illiquid": false, "exclude_tags": ["speculative"], "exclude_ids": []}}
```

Money is an integer number of **paise** (₹1 = 100 paise).

## Architecture

```
                      ┌────────────┐  MarketSnapshot   ┌──────────┐ RiskState ┌──────────┐
   price feed ───────►│ MarketData │──────────────────►│   Risk   │──────────►│ Strategy │
   (validated)        └────────────┘                   └──────────┘           └────┬─────┘
                                                                        OrderBatch │ (proposals only)
   client profile ──► Suitability ──► Investment Policy ─────────────────────────►  ▼
                                                                            ┌────────────┐
                                                        sells first,        │ Compliance │── Rejection(reason codes) ─► audit
                                                        projected portfolio └────┬───────┘
                                                                  ApprovedOrder  │ (HMAC-signed, bound to ledger version)
                                                                                 ▼
                                                                            ┌───────────┐  Fill   ┌────────┐
                                                                            │ Execution │────────►│ Ledger │ (only writer)
                                                                            └───────────┘         └────────┘
   every message ──► hash-chained audit log ──► independent ReplayVerifier (shares no code with the gate)
```

| Agent | Owns | Can it trade? |
|---|---|---|
| MarketData | price validation, EWMA risk model | no |
| Suitability | client profile → investment policy; freezes infeasible accounts | no |
| Risk | flow-adjusted drawdown, DE_RISK mode, passive-excursion detection | no |
| Strategy | target weights, rebalance triggers, **proposes** orders | **no** (read-only ledger view) |
| Compliance | pre-trade rules R01–R11, L07–L12; signs approvals | no (only authorises) |
| Execution | re-verifies signature, replay, price, version, cost; applies fills | **yes, only with a valid signed approval** |

**Why Strategy cannot bypass Compliance** (defence in depth): it holds no reference to Execution or a writable Ledger; the message bus drops messages from unauthorised senders; approvals are HMAC-signed and bound to the exact account version; the Ledger itself refuses negative cash or holdings; and an independent verifier re-checks every executed trade after the run.

Details: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) · [`docs/FINANCE.md`](docs/FINANCE.md) · [`docs/INVARIANTS.md`](docs/INVARIANTS.md) · [`docs/AI_AUDIT_LOG.md`](docs/AI_AUDIT_LOG.md) · [`DEVELOPMENT_LOG.md`](DEVELOPMENT_LOG.md)

## What "zero breaches" means (precisely)

- **Active breach** — an executed trade that creates or worsens any limit violation, or any unsuitable trade. Guaranteed 0; proven per run by the verifier.
- **Passive excursion** — a limit exceeded purely by price movement. No system can prevent this. It is detected daily, never made worse by a trade (monotone cure), and cured by risk-reducing orders. Measured: 0.44% of client-days, longest episode 2 days (full agent).

The claim is evidence on the tested seeds and scenarios, not a proof for all inputs. See "Known limits" in `docs/INVARIANTS.md`.

## Tests

| Directory | Covers |
|---|---|
| `tests/unit/` | money arithmetic (property-based), models/suitability, allocation, finance formulas vs hand calculations, market generator |
| `tests/agents/` | bus, ledger, audit chain, signing, each compliance rule, execution safeguards, full 50 × 504 run |
| `tests/adversarial/` | rogue strategy for two years; control test proving the verifier detects a broken gate |
| `tests/invariants/` | verifier on out-of-sample runs, tamper detection, property-based fuzzing of the gate |
| `tests/edge/` | corrupt/stale/halted feeds, 35% crash, infeasible and tiny clients |
| `tests/integration/` | baselines, scenarios, de-risk regressions, benchmark helpers |
| `tests/test_submission.py` | SUBMISSION.md structure and word limit |

Pre-freeze check: `APMS_FINAL=1 make test-local` also fails if any `<<PENDING` placeholder remains in `SUBMISSION.md`.

## Benchmark methodology

`python -m apms benchmark` runs: (1) three strategy variants — buy-and-hold, monthly-calendar-only, full agent — on **10 out-of-sample seed pairs (9001–9010) never used in development**, all through the same compliance gate; (2) six stress scenarios (base, crisis, rate shock, flash crash, liquidity freeze, corrupt feed); (3) the rogue-strategy attack; (4) repeated timing and per-order gate latency; (5) scaling to 100/250/500 clients. Returns are time-weighted (client flows removed); the risk-free rate is the synthetic liquid fund. Results: [`benchmarks/results/BENCHMARKS.md`](benchmarks/results/BENCHMARKS.md).

Honest headline: the full agent's measured benefit is **risk control** (passive excursions 0.44% vs 2.48% monthly-only vs 14.3% buy-and-hold; worst-client drawdown 14.0% vs 14.8% vs 18.1%). Its Sharpe edge over buy-and-hold is significant (+0.090 ± 0.020, 10/10 seeds) but over monthly rebalancing is **not** (+0.013 ± 0.018).

## Reproducibility

Exact pins for every package in `requirements.lock` (installed with `--no-deps` so a missing pin fails loudly); pinned Python base image; all randomness seeded (`numpy` PCG64); same seed ⇒ identical NAVs and identical audit-chain hash (tested).

## Repository layout

```
README.md  SUBMISSION.md  Dockerfile  Makefile  requirements.lock  pyproject.toml
config/        universe, risk bands, market model, agent settings (TOML)
data/sample/   50-client sample evaluation book
src/apms/      domain/ finance/ market/ clients/ agents/ compliance/ ledger/ simulation/ cli.py
tests/         unit/ agents/ adversarial/ invariants/ edge/ integration/
benchmarks/    results/ (measured output, committed)
docs/          ARCHITECTURE, FINANCE, INVARIANTS, AI_AUDIT_LOG
```

## Limitations

Synthetic data and a market-on-close execution model with modelled costs (no order book); the approval key lives in-process, so it stops bugs and forged messages, not malicious in-process code; the drawdown limit triggers de-risking but is not a hard loss cap; no web dashboard in this version.
