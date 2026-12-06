# PROJECT_STATUS

_Last updated: Sun 6 Dec 2026 ~15:20 IST — end of Phase 5 (FREEZE NOW)_

## Submission details
- Candidate: KOLLURU SRI LASYA
- Institution / Roll: VIT-AP University | 23BCE8219
- Problem: 5 – Autonomous Portfolio Management System
- GitHub URL: `<<PLACEHOLDER>>`
- Frozen commit SHA: `<<PLACEHOLDER>>`
- Hard cutoff: Sunday 5:00 PM IST (planned freeze ~3:00 PM)

## Completed
- [x] Phase 0 – requirements, architecture, invariants, roadmap
- [x] Phase 1 – core financial engine
- [x] Phase 2 – multi-agent system: bus, six agents, ledger, hash-chained audit, orchestrator, CLI
- [x] Phase 3 – independent replay verifier, rogue-strategy attack, sender-authorised bus, fuzzing, edge cases (121 tests passing)
- [x] Phase 4 – baselines, 6 stress scenarios, 10 out-of-sample seeds, benchmark harness, results in `benchmarks/results/` (133 tests passing)
- [x] Phase 5 – README, SUBMISSION.md (764 words, strictest count), Dockerfile, requirements.lock, Makefile, docs/FINANCE.md, docs/AI_AUDIT_LOG.md (139 tests passing, 1 skipped = pre-freeze check)

## Pending
- [ ] Phase 6 – website: NOT DONE (no time before cutoff; SUBMISSION §3 says no dashboard)
- [ ] Phase 7 – deployment: NOT DONE
- [ ] Docker image build: NOT TESTED (no Docker daemon in the build workspace). Equivalent clean-venv install from requirements.lock + run was tested.

## File inventory (new in Phase 4)
| Path | Purpose |
|---|---|
| `src/apms/simulation/baselines.py` | BuyAndHold, CalendarOnly, FullAgent (trigger-restricted strategies) |
| `src/apms/simulation/scenarios.py` | crisis, rate shock, flash crash, liquidity freeze, corrupt feed |
| `src/apms/simulation/benchmark.py` | benchmark harness; `python -m apms benchmark [--quick]` |
| `benchmarks/results/BENCHMARKS.md`, `benchmark_results.json` | MEASURED results (committed) |
| `tests/integration/test_phase4.py` | 12 tests |

(`strategy.py`: `allowed_triggers`, DE_RISK-aware orders; `risk.py`: cool-down re-entry; `config/agents.toml`: `derisk_cooldown_days`; `cli.py`: `--verify`, `benchmark`.)

## File inventory (Phase 3)
| Path | Purpose |
|---|---|
| `src/apms/simulation/verifier.py` | independent replay verifier (V01–V13) |
| `src/apms/simulation/adversarial.py` | RogueStrategyAgent |
| `tests/adversarial/`, `tests/invariants/`, `tests/edge/` | 15 tests |
| `docs/INVARIANTS.md` | invariant → test matrix, limits of the claim |

(`bus.py` now authorises senders; `orchestrator.py` audits market data.)

## File inventory (Phase 2)
| Path | Purpose |
|---|---|
| `config/agents.toml` | strategy, risk, compliance and cash-flow settings |
| `src/apms/agents/messages.py` | typed immutable messages |
| `src/apms/agents/bus.py` | deterministic FIFO message bus |
| `src/apms/agents/market_data.py` | MarketDataAgent: validation, EWMA risk model, snapshots |
| `src/apms/agents/suitability.py` | SuitabilityAgent: profiles → policies, freezes infeasible accounts |
| `src/apms/agents/risk.py` | RiskAgent: flow-adjusted drawdown, DE_RISK hysteresis, excursions |
| `src/apms/agents/strategy.py` | StrategyAgent: triggers, targets, order proposals (read-only ledger) |
| `src/apms/agents/compliance.py` | ComplianceAgent: pre-trade gate, signed approvals |
| `src/apms/agents/execution.py` | ExecutionAgent: re-verification E1–E7, fills |
| `src/apms/compliance/rules.py` | pure rule functions R01–R11, L07–L12, monotone cure |
| `src/apms/compliance/signing.py` | HMAC-SHA256 approval tokens |
| `src/apms/ledger/ledger.py` | Ledger (sole writer), LedgerReader, AccountView |
| `src/apms/ledger/audit.py` | SHA-256 hash-chained audit log |
| `src/apms/simulation/orchestrator.py` | daily clock, cash flows, results |
| `src/apms/cli.py`, `__main__.py` | `python -m apms run …` |
| `data/sample/clients.json` | 50-client sample evaluation book (seed 7) |
| `tests/agents/*.py` | 39 infrastructure, agent and end-to-end tests |

## Known issues / open decisions
- Passive excursions still occur (72–185 client-days per 25,200 on three seeds), mostly vol-budget and position-cap drift in stress periods. They are reported, never worsened by a trade, and cured over the following days. Phase 4 will measure how long each lasts.
- DE_RISK now exercised by the crisis scenario (B10, B11 fixed). Cool-down re-entry resets the high-water mark, a stated trade-off.
- No statistically significant return advantage of the full agent over calendar-only rebalancing; its measured benefit is risk control (excursions, drawdown). Do not claim otherwise.
- Worst-client drawdown in the crisis scenario (28.7%) exceeds the band-5 limit of 25%: the drawdown limit triggers de-risking, it is not a hard loss cap.
- B6 closed in Phase 3 (rogue strategy). The Phase 4 crisis scenario now also has to be benchmarked against DE_RISK behaviour (edge test shows it triggers).
- Full suite takes ~40 s; the 3-minute one-command budget must cover build + run, so `make run` runs the simulation and verifier only, not the whole test suite.

## How to run
```bash
pip install -e ".[test]"
pytest                                                   # 133 tests, ~52 s
python -m apms run --clients-file data/sample/clients.json --out reports/run.json
```

## Exact next step (candidate, before 5:00 PM IST)
1. `docker --version` then `make run` locally; confirm it prints `ok: true`, `active_breaches: 0`.
2. Create public GitHub repo; `git init && git add -A && git commit -m "Yubi challenge submission" && git push`.
3. Put repo URL and `git rev-parse HEAD` into SUBMISSION.md and README.md header; run `APMS_FINAL=1 make test-local`; commit and push; **this second commit's SHA is the one to submit** (`git rev-parse HEAD`).
4. Send name, roll no., Problem 5 title, repo URL and the SHA to your campus coordinator before 5:00 PM. Push nothing after that.
