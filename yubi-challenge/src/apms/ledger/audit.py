"""Append-only, SHA-256 hash-chained audit log.

record_k.hash = SHA256(record_{k-1}.hash ‖ canonical_json(seq, day, kind, agent, payload))

Any edit, deletion or reordering of a past record breaks every later hash, which
``verify()`` detects. The genesis hash is 64 zeros.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any

GENESIS = "0" * 64


def _canonical(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str).encode()


@dataclass(frozen=True)
class AuditRecord:
    seq: int
    day: int
    kind: str
    agent: str
    payload: dict[str, Any]
    prev_hash: str
    hash: str


class AuditLog:
    def __init__(self) -> None:
        self._records: list[AuditRecord] = []

    def append(self, day: int, kind: str, agent: str, payload: dict[str, Any]) -> AuditRecord:
        seq = len(self._records)
        prev = self._records[-1].hash if self._records else GENESIS
        body = {"seq": seq, "day": day, "kind": kind, "agent": agent, "payload": payload}
        h = hashlib.sha256(prev.encode() + _canonical(body)).hexdigest()
        rec = AuditRecord(seq, day, kind, agent, payload, prev, h)
        self._records.append(rec)
        return rec

    def __len__(self) -> int:
        return len(self._records)

    def __iter__(self):
        return iter(self._records)

    @property
    def head(self) -> str:
        return self._records[-1].hash if self._records else GENESIS

    def records(self, kind: str | None = None) -> list[AuditRecord]:
        return [r for r in self._records if kind is None or r.kind == kind]

    def verify(self) -> tuple[bool, int | None]:
        """Recompute the chain. Returns (ok, index of first bad record)."""
        prev = GENESIS
        for i, r in enumerate(self._records):
            body = {"seq": r.seq, "day": r.day, "kind": r.kind, "agent": r.agent, "payload": r.payload}
            h = hashlib.sha256(prev.encode() + _canonical(body)).hexdigest()
            if r.seq != i or r.prev_hash != prev or r.hash != h:
                return False, i
            prev = h
        return True, None
