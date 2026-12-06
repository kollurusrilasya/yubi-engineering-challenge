# Invariants and the tests that prove them

"Zero breaches" is claimed only in the following precise sense, and each row names the automated evidence.

**Active breach** = an executed trade that creates or worsens any limit violation, or any unsuitable trade. **Passive excursion** = a limit exceeded by price movement alone; reported, never worsened by a trade.

| ID | Invariant | Enforced by | Evidence (tests) |
|---|---|---|---|
| I1 | Cash ≥ 0 at all times | Compliance R06; Ledger L1 | `test_ledger_rejects_invariant_violations_atomically`, fuzz test, verifier V05 on every run |
| I2 | No short positions / leverage | Compliance R05; Ledger L2 | same as I1 |
| I3 | Exact cash accounting (paise) | Ledger L3, `money.py` integer arithmetic | `test_ledger_exact_cash_accounting`, verifier V04 (independent exact-fraction arithmetic) |
| I4 | One valid approval per fill; no replay | HMAC signature, Execution E1/E2/E5 | `test_execution_rejects_forged_and_tampered`, `_replay`, `_stale_version`; verifier V02 |
| I5 | Zero unsuitable executed trades | Compliance R04 (+ L07 cap 0); verifier V06 | `test_zero_breaches_under_attack` (rogue run), `test_fuzz_gate_never_approves_a_breach`, `test_unsuitable_buy_rejected` |
| I6 | Zero active breaches | Compliance limit rules, monotone cure | rogue run, 2 out-of-sample honest runs, fuzz test, verifier V07–V09 |
| I7 | Every intent has exactly one compliance outcome; audit chain intact | Audit recorder, hash chain | `test_audit_chain_valid_and_complete`, `test_audit_chain_detects_*`, verifier V01/V11 |
| I8 | Determinism | seeded generators, FIFO bus | `test_deterministic` (identical NAVs and audit head under different HMAC keys) |
| I9 | No look-ahead | `as_of`-only snapshots; EWMA recursion | `test_ewma_has_no_lookahead` |
| I10 | Fail-safe on bad input | Pydantic boundary, price validation, freeze | `test_invalid_client_rejected`, `test_corrupted_feed`, `test_full_market_halt`, `test_stale_prices_become_untradeable`, `test_infeasible_and_tiny_clients` |
| I11 | Strategy cannot bypass compliance | capability separation, bus sender authorisation, signatures | `test_strategy_cannot_reach_execution_or_ledger_writes`, `test_all_spoofed_messages_blocked` |
| I12 | De-risk mode honoured | Compliance R11 | `test_crash_triggers_de_risk_and_stays_compliant` |
| I14 | Excursions are cured quickly under active management | Strategy `excursion` trigger, sell-most-overweight-first | `test_active_management_cures_excursions`; benchmark §1 (longest excursion 2 days vs 357 for buy-and-hold) |
| I13 | Replayed state equals live ledger | verifier V12 | every `verify_run(..., ledger)` call |

## Independent replay verifier
`simulation/verifier.py` imports none of the compliance, money, policy or ledger modules. It re-derives suitability from raw config, uses exact `Fraction` arithmetic, and rebuilds the EWMA risk model from audited prices. The control test `test_verifier_catches_broken_compliance` shows it detects violations when the gate is deliberately broken, so a clean report is meaningful.

## Known limits of the claim
- The HMAC key lives in the same process: it stops bugs and forged messages, not malicious in-process code.
- Both the gate and the verifier read the same config; a wrong *limit value* in the config would pass both.
- Passive excursions occur and are cured by later trades; they are measured in Phase 4.
- Zero breaches is shown on the tested seeds and scenarios, not proven for all inputs.
