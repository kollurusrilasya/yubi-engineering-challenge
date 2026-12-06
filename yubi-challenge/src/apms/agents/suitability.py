"""SuitabilityAgent — owns client profiles and their Investment Policy Statements.

At start-up it converts every client profile into an ``InvestmentPolicy``. A
profile that cannot produce a feasible policy is FROZEN (no trading) rather
than crashing the run (fail-safe, invariant I10). Strategy and Compliance read
policies from this agent, so both always use the same suitability decision.
"""

from __future__ import annotations

from collections.abc import Sequence

from apms.agents.messages import AgentEvent
from apms.config import AppConfig
from apms.domain.models import ClientProfile
from apms.domain.policy import InfeasiblePolicyError, InvestmentPolicy, build_policy


class SuitabilityAgent:
    name = "suitability"

    def __init__(self, cfg: AppConfig, profiles: Sequence[ClientProfile]):
        self.profiles = {p.client_id: p for p in profiles}
        self._policies: dict[str, InvestmentPolicy] = {}
        self.frozen: dict[str, str] = {}
        self.events: list[AgentEvent] = []
        for p in profiles:
            try:
                pol = build_policy(p, cfg.universe, cfg.bands, cfg.policy)
                self._policies[p.client_id] = pol
                self.events.append(AgentEvent(self.name, 0, p.client_id, "POLICY_BUILT",
                    f"band {pol.requested_band}->{pol.effective_band}, "
                    f"{len(pol.permitted)} permitted instruments, vol budget {pol.vol_budget:.0%}"))
            except InfeasiblePolicyError as exc:
                self.frozen[p.client_id] = str(exc)
                self.events.append(AgentEvent(self.name, 0, p.client_id, "ACCOUNT_FROZEN", str(exc)))

    def policy(self, client_id: str) -> InvestmentPolicy | None:
        return self._policies.get(client_id)
