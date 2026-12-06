"""Baseline strategies for benchmarking.

Both baselines run through the SAME pipeline as the full agent — same market,
same clients, same costs and the same compliance gate — and differ only in
which rebalance triggers they may use. That isolates what active management
(excursion cures, drift and risk-mode rebalancing) adds.

BuyAndHold     invests at day 0 (and sells only to fund withdrawals); never rebalances.
CalendarOnly   as above plus the monthly calendar rebalance; ignores drift, risk mode, excursions.
FullAgent      every trigger (the production StrategyAgent).
"""

from __future__ import annotations

from apms.agents.strategy import StrategyAgent


class BuyAndHold(StrategyAgent):
    allowed_triggers = frozenset({"initial", "withdrawal"})


class CalendarOnly(StrategyAgent):
    allowed_triggers = frozenset({"initial", "withdrawal", "calendar"})


class FullAgent(StrategyAgent):
    allowed_triggers = None


VARIANTS = {"buy_and_hold": BuyAndHold, "calendar_only": CalendarOnly, "full_agent": FullAgent}
