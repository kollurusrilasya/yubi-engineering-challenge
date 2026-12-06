# AI assistance audit log

## Tools used
- **Claude (Anthropic)** — used for architecture, code, test and documentation drafting across all phases. Code was executed and tested during development; claims in this repository come from tests and benchmark runs, not from the model's say-so.
- No other AI tools are recorded here. (Candidate: add any other tool you used yourself.)

## Defects in AI-generated work that were found and fixed
All are real, discovered by running tests or experiments, and recorded in more detail in `DEVELOPMENT_LOG.md`.

| ID | AI-generated flaw | How it was found | Fix and regression test |
|---|---|---|---|
| B1 | The design gave the Conservative band a 10% equity target while its own risk rules excluded every equity instrument — an unreachable target. | Checking which instruments each band can hold while writing the config. | Band 1 became cash + bonds; `band_config_problems()` checks all bands; `test_detects_band_rating_contradiction`. |
| B2 | Allocation projection by 200-step bisection returned weights summing to **2.0** when one target was 5e-68 (search bracket ~1e67 wide). | Hypothesis property test. | Replaced with an exact piecewise-linear solve; `test_projection_regression_tiny_target`. |
| B3 | `sharpe()` returned 6.9e16 for a constant series (std of a constant array is ~1e-19, not 0). | Hand-written unit test. | Dispersion floor of 1e-12. |
| B4 | A test asserted the wrong expectation for the rebalance band; the first attempted fix contradicted its own comment. | Review before running. | Rewritten as two unambiguous tests. |
| B5 | Strategy deadlocked against compliance: targets at 99.5% of caps plus fixed-order sells (a cost on one sale raised another position's over-cap weight) gave 4,387 rejections. | Full simulation; rejection breakdown by code. | Targets at 95% of caps; most-overweight sold first; rejections fell to 34–94. |
| B6 | End-to-end suitability test was vacuous: it passed even with the suitability check removed. | Mutation test (deliberately disabling the rule). | Rogue-strategy adversarial run. |
| B7 | Audit stored numpy values with `repr`, giving unparseable `np.float64(...)` strings. | First verifier run crashed. | Serialise with `.tolist()`. |
| B8 | Message bus let any agent publish any message type; a rogue strategy injected fake `Fill` messages that the audit logged as genuine (73,627 findings, ledger/audit mismatch). | Independent verifier on the rogue run. | Sender-authorised bus; spoofed messages dropped and audited; `test_all_spoofed_messages_blocked`. |
| B9 | Suitability turned out to be enforced twice (R04 and the zero position cap), so the end-to-end test alone did not prove R04. | Mutation test. | Documented; fuzz and unit tests carry the R04 proof. |
| B10 | Strategy was unaware of DE_RISK mode and proposed 80,541 buys that compliance had to reject. | Crisis scenario; rejection breakdown. | Mode-aware order construction; `test_strategy_does_not_spam_blocked_orders_in_de_risk`. |
| B11 | DE_RISK was effectively permanent (39/50 clients stuck at end of crisis). | Crisis scenario. | 63-day cool-down re-entry; `test_clients_re_enter_after_cooldown`. |
| B12 | Scenario builder had a nonsensical expression and shocked one row too late. | Review before running. | Exact-row tests `test_shocks_land_on_the_documented_days`. |

## What the model's output was NOT trusted for
Performance claims (every number comes from `python -m apms benchmark`), the word count (checked by a test), and the zero-breach claim (checked by an independent verifier with a control test).

## Candidate understanding notes (to be completed by the candidate)
Before the technical defense, add in your own words: why active/passive breach, why the monotone-cure rule is sound, why the bus restricts senders, and what the benchmark does and does not show.
