"""The Ledger: the single owner of account state.

Only the ExecutionAgent (fills) and the Orchestrator (client cash flows) hold a
reference to the writable Ledger. Every other agent gets a ``LedgerReader``,
which exposes immutable snapshots only.

Hard invariants enforced on every mutation (last line of defence):
  L1  cash_paise >= 0
  L2  every position qty >= 0
  L3  exact cash accounting: BUY  cash' = cash − notional − cost
                             SELL cash' = cash + notional − cost
  L4  version increases by exactly 1 per mutation
A violating mutation raises ``LedgerInvariantError`` and leaves the account unchanged.
"""

from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Mapping

from apms.agents.messages import Fill, Side
from apms.domain.account import Account
from apms.domain.money import notional_paise


class LedgerInvariantError(RuntimeError):
    pass


@dataclass(frozen=True)
class AccountView:
    client_id: str
    cash_paise: int
    positions: Mapping[str, int]
    version: int
    frozen: bool
    pending_withdrawal_paise: int

    def nav_paise(self, prices: Mapping[str, float]) -> int:
        return self.cash_paise + sum(notional_paise(q, prices[i]) for i, q in self.positions.items() if q)


class Ledger:
    def __init__(self, accounts: list[Account]):
        ids = [a.client_id for a in accounts]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate client ids")
        self._acc: dict[str, Account] = {a.client_id: a for a in accounts}
        self._pending: dict[str, int] = {i: 0 for i in ids}
        self.withdrawals_paid: dict[str, int] = {i: 0 for i in ids}

    # ---------------- read side ----------------
    @property
    def client_ids(self) -> list[str]:
        return list(self._acc)

    def view(self, client_id: str) -> AccountView:
        a = self._acc[client_id]
        return AccountView(
            client_id=a.client_id,
            cash_paise=a.cash_paise,
            positions=MappingProxyType(dict(a.positions)),
            version=a.version,
            frozen=a.frozen,
            pending_withdrawal_paise=self._pending[client_id],
        )

    def reader(self) -> "LedgerReader":
        return LedgerReader(self)

    # ---------------- write side ----------------
    def _bump(self, a: Account) -> None:
        a.version += 1

    def apply_fill(self, fill: Fill) -> None:
        a = self._acc[fill.client_id]
        if a.frozen:
            raise LedgerInvariantError(f"{a.client_id} is frozen")
        if fill.qty_micro <= 0 or fill.notional_paise < 0 or fill.cost_paise < 0:
            raise LedgerInvariantError("fill quantities must be positive")
        if fill.notional_paise != notional_paise(fill.qty_micro, fill.price):
            raise LedgerInvariantError("fill notional inconsistent with qty × price")
        q0 = a.positions.get(fill.instrument_id, 0)
        if fill.side is Side.BUY:
            new_cash = a.cash_paise - fill.notional_paise - fill.cost_paise
            new_q = q0 + fill.qty_micro
        else:
            new_cash = a.cash_paise + fill.notional_paise - fill.cost_paise
            new_q = q0 - fill.qty_micro
        if new_cash < 0:
            raise LedgerInvariantError(f"{a.client_id}: cash would be {new_cash}")
        if new_q < 0:
            raise LedgerInvariantError(f"{a.client_id}: {fill.instrument_id} qty would be {new_q}")
        a.cash_paise = new_cash
        if new_q:
            a.positions[fill.instrument_id] = new_q
        else:
            a.positions.pop(fill.instrument_id, None)
        self._bump(a)

    def deposit(self, client_id: str, amount_paise: int) -> None:
        if amount_paise <= 0:
            raise ValueError("deposit must be positive")
        a = self._acc[client_id]
        a.cash_paise += amount_paise
        self._bump(a)

    def request_withdrawal(self, client_id: str, amount_paise: int) -> None:
        if amount_paise <= 0:
            raise ValueError("withdrawal must be positive")
        self._pending[client_id] += amount_paise
        self._bump(self._acc[client_id])

    def settle_withdrawal(self, client_id: str) -> int:
        """Pay as much pending withdrawal as settlement cash allows. Returns amount paid."""
        a = self._acc[client_id]
        pay = min(a.cash_paise, self._pending[client_id])
        if pay > 0:
            a.cash_paise -= pay
            self._pending[client_id] -= pay
            self.withdrawals_paid[client_id] += pay
            self._bump(a)
        return pay

    def freeze(self, client_id: str, reason: str) -> None:
        a = self._acc[client_id]
        a.frozen, a.frozen_reason = True, reason
        self._bump(a)


class LedgerReader:
    """Read-only facade. Has no method that can change account state."""

    __slots__ = ("_ledger",)

    def __init__(self, ledger: Ledger):
        object.__setattr__(self, "_ledger", ledger)

    def __setattr__(self, *_):  # pragma: no cover - defensive
        raise AttributeError("LedgerReader is read-only")

    def view(self, client_id: str) -> AccountView:
        return self._ledger.view(client_id)

    @property
    def client_ids(self) -> list[str]:
        return self._ledger.client_ids
