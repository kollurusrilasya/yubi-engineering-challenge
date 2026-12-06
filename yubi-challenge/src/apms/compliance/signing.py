"""HMAC-SHA256 approval tokens.

The ComplianceAgent signs each ApprovedOrder; the ExecutionAgent re-verifies the
signature before touching the ledger. Any change to the order (quantity, side,
instrument, price, expected ledger version, ...) invalidates the signature.

Scope: this protects against programming errors and tampered or forged messages.
It is not a defence against malicious code running inside the same process,
which could read the key.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets

from apms.agents.messages import ApprovedOrder, OrderIntent


def _payload(intent: OrderIntent, approval_id: str, version: int, ruleset: str,
             price: float, est_cost: int) -> bytes:
    body = {
        "intent_id": intent.intent_id, "client_id": intent.client_id, "day": intent.day,
        "instrument_id": intent.instrument_id, "side": intent.side.value,
        "qty_micro": intent.qty_micro, "approval_id": approval_id,
        "expected_ledger_version": version, "ruleset_version": ruleset,
        "price": repr(float(price)), "est_cost_paise": est_cost,
    }
    return json.dumps(body, sort_keys=True, separators=(",", ":")).encode()


class ApprovalSigner:
    def __init__(self, key: bytes | None = None):
        self._key = key if key is not None else secrets.token_bytes(32)
        if len(self._key) < 16:
            raise ValueError("HMAC key too short")

    def sign(self, intent: OrderIntent, approval_id: str, version: int, ruleset: str,
             price: float, est_cost: int) -> str:
        return hmac.new(self._key, _payload(intent, approval_id, version, ruleset, price, est_cost),
                        hashlib.sha256).hexdigest()

    def verify(self, order: ApprovedOrder) -> bool:
        expected = self.sign(order.intent, order.approval_id, order.expected_ledger_version,
                             order.ruleset_version, order.price, order.est_cost_paise)
        return hmac.compare_digest(expected, order.signature)
